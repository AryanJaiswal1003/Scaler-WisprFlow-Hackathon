import type { Page, TestInfo } from "@playwright/test"

/** Pretend the server has a speech provider (Sarvam) and, optionally, server speech-to-text. */
export async function serverVoices(page: Page, { output, input }: { output: boolean; input: boolean }) {
  await page.route("**/api/v1/system/capabilities", async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    body.voice.speech_output = { available: output, provider: output ? "sarvam" : null, languages: ["en", "hi", "kn"], requires_consent: ["EXTERNAL_SPEECH_PROCESSING"] }
    if (input) body.voice.live_voice = { ...body.voice.live_voice, available: true, provider: "deepgram", reason: null }
    await route.fulfill({ response, json: body })
  })
}

type VoiceOptions = { utterances?: string[]; voices?: string[]; recognitionError?: string; language?: "en" | "hi" | "kn" }

/** Replace browser speech recognition and synthesis with a scripted microphone and a recording speaker. */
export async function scriptedVoice(page: Page, { utterances = [], voices = ["en-IN", "hi-IN", "kn-IN"], recognitionError, language = "en" }: VoiceOptions) {
  await page.addInitScript(({ script, voiceLangs, failWith, interfaceLanguage }) => {
    const scope = window as unknown as Record<string, unknown>
    scope.__voiceScript = [...script]
    scope.__spoken = []
    scope.__listens = 0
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
    const scope = window as unknown as { __spoken?: string[]; __listens?: number; __voiceScript?: string[] }
    return { spoken: scope.__spoken ?? null, listens: scope.__listens ?? null, unusedAnswers: scope.__voiceScript ?? null }
  }).catch((error: unknown) => ({ error: String(error) }))
  await testInfo.attach("voice-state.json", { body: JSON.stringify(state, null, 2), contentType: "application/json" })
}
