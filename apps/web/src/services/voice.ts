import { useCallback, useEffect, useRef, useState } from "react"
import { api } from "./api"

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

export function browserRecognitionSupported() {
  return recognitionConstructor() !== null
}

type VoiceInputOptions = {
  serverAvailable: boolean
  language?: string
  /** Records consent before the microphone opens (skipped when signed out). */
  beforeStart?: () => Promise<void>
  /** Final text to append to the answer box. */
  onFinal: (text: string) => void
  onError: (message: string) => void
  messages: { unavailable: string; failed: string; denied: string }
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
  }, [arm, finish, language, messages.denied, messages.failed, messages.unavailable])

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
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" })
      if (blob.size === 0) return
      const body = new FormData()
      body.set("audio", blob, `dictation.${blob.type.includes("webm") ? "webm" : "wav"}`)
      setTranscribing(true)
      void api<{ transcript: string }>("/api/v1/voice/transcribe", { method: "POST", body })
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
  }, [arm, clearTimers, finish, messages.failed, messages.unavailable, silenceMs])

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

/**
 * Speak a helper turn without interrupting what is already being said, so a
 * reply and the read-back that follows it are heard in order.
 */
export function say(text: string, language: string | undefined, onDone?: (finished: boolean) => void) {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) { onDone?.(false); return }
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = speechLocale(language)
  utterance.rate = 0.92
  const voice = pickVoice(window.speechSynthesis.getVoices(), utterance.lang)
  if (voice) utterance.voice = voice
  utterance.onend = () => onDone?.(true)
  utterance.onerror = () => onDone?.(false)
  window.speechSynthesis.speak(utterance)
}

export function useSpeak(language?: string) {
  const supported = typeof window !== "undefined" && "speechSynthesis" in window
  const [speakingId, setSpeakingId] = useState<string | null>(null)
  useEffect(() => () => { if (supported) window.speechSynthesis.cancel() }, [supported])
  const speak = useCallback((id: string, text: string) => {
    if (!supported) return
    window.speechSynthesis.cancel()
    if (speakingId === id) { setSpeakingId(null); return }
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = speechLocale(language)
    utterance.rate = 0.92
    const voice = pickVoice(window.speechSynthesis.getVoices(), utterance.lang)
    if (voice) utterance.voice = voice
    utterance.onend = () => setSpeakingId(null)
    utterance.onerror = () => setSpeakingId(null)
    setSpeakingId(id)
    window.speechSynthesis.speak(utterance)
  }, [language, speakingId, supported])
  return { supported, speakingId, speak }
}

/** Shared consent step for the microphone (both engines send audio off-device). */
const consentRecorded = new Set<string>()

export async function recordVoiceConsent(policyVersion: string | undefined) {
  // Once per policy version per page load, not a new consent row on every tap.
  if (!policyVersion || consentRecorded.has(policyVersion)) return
  for (const purpose of ["MICROPHONE_PROCESSING", "EXTERNAL_SPEECH_PROCESSING"]) {
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose, granted: true, policy_version: policyVersion }) })
  }
  consentRecorded.add(policyVersion)
}
