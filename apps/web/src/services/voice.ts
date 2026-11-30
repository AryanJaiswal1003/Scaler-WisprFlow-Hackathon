import { useCallback, useEffect, useRef, useState } from "react"
import { api, apiBlob } from "./api"
import { latestGranted, type Consent, type Policy } from "../domain"

export type VoiceEngine = "server" | "browser" | "none"

/** Server provider first (it is consented and auditable), then the browser, then typing. */
export function pickVoiceEngine({ serverAvailable, browserRecognition }: { serverAvailable: boolean; browserRecognition: boolean }): VoiceEngine {
  if (serverAvailable) return "server"
  if (browserRecognition) return "browser"
  return "none"
}

const LOCALES: Record<string, string> = { en: "en-IN", hi: "hi-IN", kn: "kn-IN" }

export function speechLocale(language: string | undefined): string {
  return (language && LOCALES[language.split("-")[0]]) || "en-IN"
}

// Minimal Web Speech API typings (not in the TypeScript DOM lib).
type RecognitionResult = { isFinal: boolean; 0: { transcript: string } }
type RecognitionEvent = { resultIndex: number; results: ArrayLike<RecognitionResult> }
type Recognition = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: RecognitionEvent) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}
type RecognitionConstructor = new () => Recognition

function recognitionConstructor(): RecognitionConstructor | null {
  if (typeof window === "undefined") return null
  const scope = window as unknown as { SpeechRecognition?: RecognitionConstructor; webkitSpeechRecognition?: RecognitionConstructor }
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null
}

/**
 * Some browsers (Brave, some privacy builds) ship the Web Speech API without a
 * working speech service, so recognition fails with a "network" error. After
 * that failure the browser is not offered for speech again in this page load.
 */
export function browserSpeechUsable({ hasApi, failed }: { hasApi: boolean; failed: boolean }) {
  return hasApi && !failed
}

/** Set once the browser's speech service failed in this page load. */
let browserSpeechFailed = false

export function browserRecognitionSupported() {
  return browserSpeechUsable({ hasApi: recognitionConstructor() !== null, failed: browserSpeechFailed })
}

/** Sample rate Wispr Flow expects; also fine for Deepgram. */
const UPLOAD_RATE = 16_000

/** Mono 16-bit PCM WAV from samples in -1..1. */
export function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const ascii = (offset: number, text: string) => { for (let index = 0; index < text.length; index += 1) view.setUint8(offset + index, text.charCodeAt(index)) }
  ascii(0, "RIFF")
  view.setUint32(4, 36 + samples.length * 2, true)
  ascii(8, "WAVE")
  ascii(12, "fmt ")
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  ascii(36, "data")
  view.setUint32(40, samples.length * 2, true)
  samples.forEach((sample, index) => {
    const clamped = Math.max(-1, Math.min(1, sample))
    view.setInt16(44 + index * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
  })
  return new Blob([buffer], { type: "audio/wav" })
}

/**
 * Browsers record WebM or MP4; Wispr Flow accepts only 16 kHz WAV. Decode the
 * recording and resample it to mono 16 kHz. Returns the original when the
 * browser cannot decode it.
 */
export async function toUploadWav(recording: Blob): Promise<Blob> {
  if (typeof OfflineAudioContext === "undefined" || typeof AudioContext === "undefined") return recording
  const context = new AudioContext()
  try {
    const decoded = await context.decodeAudioData(await recording.arrayBuffer())
    const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * UPLOAD_RATE)), UPLOAD_RATE)
    const source = offline.createBufferSource()
    source.buffer = decoded
    source.connect(offline.destination)
    source.start()
    const rendered = await offline.startRendering()
    return encodeWav(rendered.getChannelData(0), UPLOAD_RATE)
  } catch {
    return recording
  } finally {
    void context.close().catch(() => undefined)
  }
}

type VoiceInputOptions = {
  serverAvailable: boolean
  language?: string
  /** Records consent before the microphone opens (skipped when signed out). */
  beforeStart?: () => Promise<void>
  /** Final text to append to the answer box. */
  onFinal: (text: string) => void
  onError: (message: string) => void
  messages: { unavailable: string; failed: string; denied: string; blocked?: string }
  /** Stop by itself after this much quiet once something was said (voice-first, hands-free). */
  silenceMs?: number
  /** Called when a listening session ends, with everything heard in it. */
  onEnd?: (heard: string) => void
}

/** Give up listening when nobody speaks at all for this long. */
const IDLE_MS = 10_000
/** Loudness (0..1 RMS) above which the recorder treats input as speech. */
const SPEECH_LEVEL = 0.04

export function useVoiceInput({ serverAvailable, language, beforeStart, onFinal, onError, messages, silenceMs, onEnd }: VoiceInputOptions) {
  const engine = pickVoiceEngine({ serverAvailable, browserRecognition: browserRecognitionSupported() })
  const [listening, setListening] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [interim, setInterim] = useState("")
  const recognitionRef = useRef<Recognition | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const callbacks = useRef({ onFinal, onError, onEnd })
  callbacks.current = { onFinal, onError, onEnd }
  const heardRef = useRef("")
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const meterRef = useRef<{ context: AudioContext; interval: ReturnType<typeof setInterval> } | null>(null)

  const clearTimers = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = null
    if (meterRef.current) {
      clearInterval(meterRef.current.interval)
      void meterRef.current.context.close().catch(() => undefined)
      meterRef.current = null
    }
  }, [])

  useEffect(() => () => {
    clearTimers()
    recognitionRef.current?.abort()
    recorderRef.current?.stream.getTracks().forEach((track) => track.stop())
  }, [clearTimers])

  const stopNow = useCallback(() => {
    recognitionRef.current?.stop()
    if (recorderRef.current?.state === "recording") recorderRef.current.stop()
  }, [])

  /** (Re)arm the auto-stop: a short wait after speech, a longer one before any. */
  const arm = useCallback((spoke: boolean) => {
    if (!silenceMs) return
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = setTimeout(stopNow, spoke ? silenceMs : IDLE_MS)
  }, [silenceMs, stopNow])

  const finish = useCallback(() => {
    clearTimers()
    const heard = heardRef.current.trim()
    heardRef.current = ""
    if (heard) callbacks.current.onEnd?.(heard)
  }, [clearTimers])

  const startBrowser = useCallback(() => {
    const Constructor = recognitionConstructor()
    if (!Constructor) throw new Error(messages.unavailable)
    const recognition = new Constructor()
    recognition.lang = speechLocale(language)
    recognition.continuous = true
    recognition.interimResults = true
    recognition.onresult = (event) => {
      let live = ""
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index]
        const text = result[0].transcript.trim()
        if (!text) continue
        if (result.isFinal) {
          callbacks.current.onFinal(text)
          heardRef.current = `${heardRef.current} ${text}`.trim()
        } else live = `${live} ${text}`.trim()
      }
      setInterim(live)
      arm(true)
    }
    recognition.onerror = (event) => {
      if (event.error === "aborted" || event.error === "no-speech") return
      if (event.error === "network") {
        // The browser has no working speech service (Brave, some privacy builds): stop offering it.
        browserSpeechFailed = true
        callbacks.current.onError(messages.blocked ?? messages.failed)
        return
      }
      callbacks.current.onError(event.error === "not-allowed" || event.error === "service-not-allowed" ? messages.denied : messages.failed)
    }
    recognition.onend = () => {
      recognitionRef.current = null
      setInterim("")
      setListening(false)
      finish()
    }
    recognitionRef.current = recognition
    heardRef.current = ""
    recognition.start()
    setListening(true)
    arm(false)
  }, [arm, finish, language, messages.blocked, messages.denied, messages.failed, messages.unavailable])

  const startServer = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") throw new Error(messages.unavailable)
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const recorder = new MediaRecorder(stream)
    const chunks: Blob[] = []
    recorder.ondataavailable = (event) => { if (event.data.size > 0) chunks.push(event.data) }
    recorder.onstop = () => {
      clearTimers()
      stream.getTracks().forEach((track) => track.stop())
      recorderRef.current = null
      setListening(false)
      const recording = new Blob(chunks, { type: recorder.mimeType || "audio/webm" })
      if (recording.size === 0) return
      setTranscribing(true)
      void toUploadWav(recording)
        .then((blob) => {
          const body = new FormData()
          body.set("audio", blob, `dictation.${blob.type === "audio/wav" ? "wav" : blob.type.includes("mp4") ? "mp4" : "webm"}`)
          body.set("language", (language ?? "en").split("-")[0])
          return api<{ transcript: string }>("/api/v1/voice/transcribe", { method: "POST", body })
        })
        .then((result) => {
          const text = result.transcript.trim()
          if (!text) return
          callbacks.current.onFinal(text)
          heardRef.current = text
        })
        .catch((caught) => callbacks.current.onError(caught instanceof Error ? caught.message : messages.failed))
        .finally(() => { setTranscribing(false); finish() })
    }
    recorderRef.current = recorder
    heardRef.current = ""
    recorder.start()
    setListening(true)
    if (silenceMs && typeof AudioContext !== "undefined") {
      // No speech-to-text until the recording ends, so listen to loudness instead: stop after a pause.
      const context = new AudioContext()
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      context.createMediaStreamSource(stream).connect(analyser)
      const samples = new Float32Array(analyser.fftSize)
      let spoke = false
      const interval = setInterval(() => {
        analyser.getFloatTimeDomainData(samples)
        let sum = 0
        for (const sample of samples) sum += sample * sample
        if (Math.sqrt(sum / samples.length) > SPEECH_LEVEL) { spoke = true; arm(true) }
      }, 150)
      meterRef.current = { context, interval }
      arm(spoke)
    }
  }, [arm, clearTimers, finish, language, messages.failed, messages.unavailable, silenceMs])

  const stop = stopNow

  const toggle = useCallback(async () => {
    if (listening) { stop(); return }
    if (engine === "none") { callbacks.current.onError(messages.unavailable); return }
    try {
      await beforeStart?.()
      if (engine === "server") await startServer()
      else startBrowser()
    } catch (caught) {
      setListening(false)
      const name = caught instanceof DOMException ? caught.name : ""
      callbacks.current.onError(name === "NotAllowedError" ? messages.denied : caught instanceof Error && caught.message ? caught.message : messages.failed)
    }
  }, [beforeStart, engine, listening, messages.denied, messages.failed, messages.unavailable, startBrowser, startServer, stop])

  /** Start without a tap, e.g. after the helper finished speaking. Failures stay quiet. */
  const start = useCallback(async () => {
    if (listening || transcribing || engine === "none") return
    try {
      await beforeStart?.()
      if (engine === "server") await startServer()
      else startBrowser()
    } catch {
      setListening(false)
    }
  }, [beforeStart, engine, listening, startBrowser, startServer, transcribing])

  return { engine, listening, transcribing, interim, toggle, start, stop }
}

/** Reads text aloud with the device voice; used for every assistant question. */
const NATURAL_VOICE = /natural|neural|google|premium|enhanced|online/i

/**
 * The voice that sounds most like a person for this language: an exact match
 * (Android writes "hi_IN"), then the bare language, preferring natural or
 * neural voices. Never a voice of another language, which would mangle Hindi
 * or Kannada words.
 */
export function pickVoice(voices: readonly SpeechSynthesisVoice[], lang: string): SpeechSynthesisVoice | undefined {
  const wanted = lang.toLowerCase()
  const base = wanted.split("-")[0]
  const tag = (voice: SpeechSynthesisVoice) => voice.lang.toLowerCase().replace("_", "-")
  const exact = voices.filter((voice) => tag(voice) === wanted)
  const loose = exact.length ? exact : voices.filter((voice) => tag(voice) === base || tag(voice).startsWith(`${base}-`))
  return loose.find((voice) => NATURAL_VOICE.test(voice.name)) ?? loose[0]
}

/** Text as a voice should say it: the emergency number 112 is said "one one two". */
export function speakable(text: string): string {
  return text.replace(/(?<!\d)112(?!\d)/g, "1 1 2")
}

/** The device's voices; Chrome fills the list a moment after page load. */
function deviceVoices(): Promise<SpeechSynthesisVoice[]> {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return Promise.resolve([])
  const now = window.speechSynthesis.getVoices()
  if (now.length > 0) return Promise.resolve(now)
  return new Promise((resolve) => {
    const done = () => resolve(window.speechSynthesis.getVoices())
    window.speechSynthesis.addEventListener?.("voiceschanged", done, { once: true })
    setTimeout(done, 1000)
  })
}

/** Where speech for this language comes from on this device. */
export type SpeechSource = "device" | "server" | "none"

export async function speechSourceFor(language: string | undefined, serverAvailable: boolean): Promise<SpeechSource> {
  if (pickVoice(await deviceVoices(), speechLocale(language))) return "device"
  return serverAvailable ? "server" : "none"
}

type SayOptions = { server?: boolean; interrupt?: boolean }

let serverQueue: Promise<unknown> = Promise.resolve()
let serverAudio: HTMLAudioElement | null = null
let speechGeneration = 0

/** Stop whatever is being said, on the device or from the server. */
export function stopSpeaking() {
  speechGeneration += 1
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel()
  serverAudio?.pause()
  serverAudio = null
}

async function playFromServer(text: string, language: string | undefined, generation: number): Promise<boolean> {
  if (generation !== speechGeneration) return false
  try {
    const blob = await apiBlob("/api/v1/voice/synthesize", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: speakable(text), language: (language ?? "en").split("-")[0] }) })
    if (generation !== speechGeneration) return false
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    serverAudio = audio
    return await new Promise<boolean>((resolve) => {
      const end = (finished: boolean) => { URL.revokeObjectURL(url); if (serverAudio === audio) serverAudio = null; resolve(finished) }
      audio.onended = () => end(true)
      audio.onerror = () => end(false)
      audio.onpause = () => { if (!audio.ended) end(false) }
      audio.play().catch(() => end(false))
    })
  } catch {
    return false
  }
}

/**
 * Say text out loud. Uses a device voice for the language when the phone has
 * one, otherwise the server's voice (Sarvam) when it is available. Never reads
 * Hindi or Kannada in a voice of another language. Without `interrupt`, it
 * waits for what is already being said, so a reply and the read-back after it
 * are heard in order.
 */
export function say(text: string, language: string | undefined, onDone?: (finished: boolean) => void, options: SayOptions = {}) {
  if (typeof window === "undefined" || !text.trim()) { onDone?.(false); return }
  if (options.interrupt) stopSpeaking()
  const generation = speechGeneration
  const lang = speechLocale(language)
  void deviceVoices().then((voices) => {
    if (generation !== speechGeneration) { onDone?.(false); return }
    const voice = pickVoice(voices, lang)
    if (voice && "speechSynthesis" in window) {
      const utterance = new SpeechSynthesisUtterance(speakable(text))
      utterance.lang = lang
      utterance.rate = 0.92
      try { utterance.voice = voice } catch { /* the language tag still selects a voice */ }
      utterance.onend = () => onDone?.(true)
      utterance.onerror = () => onDone?.(false)
      window.speechSynthesis.speak(utterance)
      return
    }
    if (options.server) {
      serverQueue = serverQueue.then(() => playFromServer(text, language, generation)).then((finished) => onDone?.(finished))
      return
    }
    onDone?.(false)
  })
}

export function useSpeak(language?: string, server = false) {
  const supported = typeof window !== "undefined" && ("speechSynthesis" in window || server)
  const [speakingId, setSpeakingId] = useState<string | null>(null)
  // Only stop speech this button started; buttons come and go as the chat re-renders.
  const mine = useRef(false)
  useEffect(() => () => { if (mine.current) stopSpeaking() }, [])
  const speak = useCallback((id: string, text: string) => {
    if (!supported) return
    if (speakingId === id) { stopSpeaking(); mine.current = false; setSpeakingId(null); return }
    mine.current = true
    setSpeakingId(id)
    say(text, language, () => { mine.current = false; setSpeakingId((current) => (current === id ? null : current)) }, { interrupt: true, server })
  }, [language, server, speakingId, supported])
  return { supported, speakingId, speak }
}

/**
 * Shared consent step for the microphone (both engines send audio off-device).
 * Asks the server what is currently granted, so a withdrawal is respected and a
 * tap does not add a new consent row when consent is already in place.
 */
export async function recordVoiceConsent(policyVersion: string | undefined) {
  // Server speech-to-text refuses audio without these consents, so look up the policy when not given.
  const version = policyVersion ?? (await api<Policy>("/api/v1/privacy/policy")).version
  const consents = await api<Consent[]>("/api/v1/users/me/consents")
  for (const purpose of ["MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"]) {
    if (latestGranted(consents, purpose)) continue
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose, granted: true, policy_version: version }) })
  }
}
