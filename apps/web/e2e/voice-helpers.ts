import type { Page, TestInfo } from "@playwright/test"
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

/** Pretend the server has a speech provider (Sarvam) and, optionally, server speech-to-text. */
export async function serverVoices(page: Page, { output, input }: { output: boolean; input: boolean }) {
  await page.route("**/api/v1/system/capabilities", async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    body.voice.speech_output = { available: output, provider: output ? "sarvam" : null, languages: ["en", "hi", "kn"], requires_consent: ["EXTERNAL_SPEECH_PROCESSING"] }
    body.voice.live_voice = input ? { ...body.voice.live_voice, available: true, provider: "deepgram", reason: null } : { ...body.voice.live_voice, available: false }
    await route.fulfill({ response, json: body })
  })
}

type VoiceOptions = { utterances?: string[]; voices?: string[]; recognitionError?: string; language?: "en" | "hi" | "kn" }

/** Replace browser speech recognition and synthesis with a scripted microphone and a recording speaker. */
export async function scriptedVoice(page: Page, { utterances = [], voices = ["en-IN", "hi-IN", "kn-IN"], recognitionError, language = "en" }: VoiceOptions) {
  // The scripted microphone is the browser's; a server with Deepgram would take over listening.
  await page.route("**/api/v1/system/capabilities", async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    body.voice.live_voice = { ...body.voice.live_voice, available: false }
    await route.fulfill({ response, json: body })
  })
  await page.addInitScript(({ script, voiceLangs, failWith, interfaceLanguage }) => {
    const scope = window as unknown as Record<string, unknown>
    scope.__voiceScript = [...script]
    scope.__spoken = []
    scope.__listens = 0
    scope.__heard = []
    class ScriptedRecognition {
      lang = ""
      continuous = false
      interimResults = false
      onresult: ((event: unknown) => void) | null = null
      onerror: ((event: unknown) => void) | null = null
      onend: (() => void) | null = null
      private stopped = false
      start() {
        scope.__listens = (scope.__listens as number) + 1
        if (failWith) {
          setTimeout(() => { this.onerror?.({ error: failWith }); this.stop() }, 50)
          return
        }
        const text = (scope.__voiceScript as string[]).shift()
        // Which answer each opening used, and the last thing Sahayak said before it.
        const said = scope.__spoken as string[]
        ;(scope.__heard as unknown[]).push({ answer: text ?? null, after: said.at(-1)?.slice(0, 60) ?? null, path: location.pathname })
        setTimeout(() => {
          if (!text || this.stopped) return
          const result = Object.assign([{ transcript: text }], { isFinal: true })
          this.onresult?.({ resultIndex: 0, results: [result] })
        }, 300)
      }
      stop() {
        if (this.stopped) return
        this.stopped = true
        setTimeout(() => this.onend?.(), 50)
      }
      abort() { this.stop() }
    }
    scope.SpeechRecognition = ScriptedRecognition
    scope.webkitSpeechRecognition = ScriptedRecognition
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        speak(utterance: SpeechSynthesisUtterance) {
          (scope.__spoken as string[]).push(utterance.text)
          setTimeout(() => utterance.onend?.(new Event("end") as SpeechSynthesisEvent), 30)
        },
        cancel() {},
        getVoices() { return voiceLangs.map((lang) => ({ name: `Test ${lang}`, lang, localService: true, default: false, voiceURI: lang })) },
        addEventListener() {},
      },
    })
    localStorage.setItem("nagarsuno.interface", interfaceLanguage)
    sessionStorage.setItem("nagarsuno.interface", interfaceLanguage)
  }, { script: utterances, voiceLangs: voices, failWith: recognitionError ?? null, interfaceLanguage: language })
}

export const spoken = (page: Page) => page.evaluate(() => (window as unknown as { __spoken: string[] }).__spoken)
export const listens = (page: Page) => page.evaluate(() => (window as unknown as { __listens: number }).__listens)

/** On failure, attach what Sahayak said and how often the microphone opened, to see where a hands-free loop stalled. */
export async function voiceDiagnostics(page: Page, testInfo: TestInfo) {
  if (testInfo.status === testInfo.expectedStatus) return
  const state = await page.evaluate(() => {
    const scope = window as unknown as { __spoken?: string[]; __listens?: number; __voiceScript?: string[]; __heard?: unknown[] }
    return { heard: scope.__heard ?? null, listens: scope.__listens ?? null, unusedAnswers: scope.__voiceScript ?? null }
  }).catch((error: unknown) => ({ error: String(error) }))
  console.log(`[voice-state] ${testInfo.title}: ${JSON.stringify(state)}`)
  await testInfo.attach("voice-state.json", { body: JSON.stringify(state, null, 2), contentType: "application/json" })
}

const fixtures = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures")

/**
 * A recorded sentence (16 kHz mono WAV in e2e/fixtures) followed by 3 s of silence, written to a
 * temporary file for Chromium's fake microphone, which loops it. The silence lets the app hear a pause.
 */
export function speechWithPause(name: "speech-en.wav" | "speech-hi.wav" | "speech-kn.wav"): string {
  const wav = readFileSync(path.join(fixtures, name))
  const dataAt = wav.indexOf("data") + 8
  const pcm = Buffer.concat([wav.subarray(dataAt), Buffer.alloc(16_000 * 2 * 3)])
  const header = Buffer.alloc(44)
  header.write("RIFF", 0); header.writeUInt32LE(36 + pcm.length, 4); header.write("WAVE", 8)
  header.write("fmt ", 12); header.writeUInt32LE(16, 16); header.writeUInt16LE(1, 20); header.writeUInt16LE(1, 22)
  header.writeUInt32LE(16_000, 24); header.writeUInt32LE(32_000, 28); header.writeUInt16LE(2, 32); header.writeUInt16LE(16, 34)
  header.write("data", 36); header.writeUInt32LE(pcm.length, 40)
  const file = path.join(mkdtempSync(path.join(tmpdir(), "nagarsuno-speech-")), name)
  writeFileSync(file, Buffer.concat([header, pcm]))
  return file
}

/** Real speech, end to end: fake microphone → pause detection → WAV → live Deepgram → the report opens with the words. */
export async function liveSpeechJourney(page: Page, { language, button, heard }: { language: "en" | "hi" | "kn"; button: string; heard: RegExp }) {
  await page.addInitScript((lang) => { localStorage.setItem("nagarsuno.interface", lang); sessionStorage.setItem("nagarsuno.interface", lang); localStorage.setItem("nagarsuno.voiceReplies", "off") }, language)
  let upload = ""
  await page.route("**/api/v1/voice/transcribe", async (route) => {
    upload = route.request().postDataBuffer()?.toString("latin1") ?? ""
    await route.continue()
  })
  await page.goto("/")
  const transcribed = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/v1/voice/transcribe", { timeout: 60_000 })
  await page.getByRole("button", { name: button }).click()
  const response = await transcribed
  if (!upload.includes(`name="language"\r\n\r\n${language}\r\n`)) throw new Error(`The upload did not name the language ${language}`)
  if (response.status() !== 200) throw new Error(`Transcription failed: ${response.status()} ${await response.text()}`)
  const body = await response.json() as { mode: string; transcript: string }
  if (body.mode !== "deepgram" || !heard.test(body.transcript)) throw new Error(`Unexpected transcript from ${body.mode}: ${body.transcript}`)
  await page.waitForURL(/\/app\/report\//, { timeout: 60_000 })
  await page.getByText(heard).first().waitFor({ timeout: 30_000 })
}
