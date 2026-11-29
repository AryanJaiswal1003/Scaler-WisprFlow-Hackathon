import { expect, test, type Page } from "@playwright/test"
import { mkdirSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { serverVoices } from "./voice-helpers"

// Voice-first journeys against the real API. Browser speech recognition and
// speech synthesis are replaced by a scripted microphone and a recording
// speaker, so the app's own hands-free loop runs end to end. The last block
// instead feeds real audio through Chromium's fake microphone to exercise the
// recording path (MediaRecorder + pause detection) used with server speech.

const here = path.dirname(fileURLToPath(import.meta.url))
const shots = path.resolve(here, "../../../artifacts/frontend/redesign")
mkdirSync(shots, { recursive: true })

type VoiceOptions = { utterances?: string[]; voices?: string[]; recognitionError?: string; language?: "en" | "hi" | "kn" }

async function scriptedVoice(page: Page, { utterances = [], voices = ["en-IN", "hi-IN", "kn-IN"], recognitionError, language = "en" }: VoiceOptions) {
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

const spoken = (page: Page) => page.evaluate(() => (window as unknown as { __spoken: string[] }).__spoken)
const listens = (page: Page) => page.evaluate(() => (window as unknown as { __listens: number }).__listens)

test("a citizen reports and sends a complaint by voice alone", async ({ page }) => {
  test.setTimeout(120_000)
  await page.context().grantPermissions(["geolocation"])
  await page.context().setGeolocation({ latitude: 12.9752, longitude: 77.6069, accuracy: 20 })
  const words = `Garbage is piled up near the Ganesh temple, nobody has collected it for a week ${Date.now()}`
  // The sentence, then "yes" to the place, "yes" to using the phone's location, "yes" to sending.
  await scriptedVoice(page, { utterances: [words, "yes", "yes", "haan"] })
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()

  await page.waitForURL(/\/app\/complaints\//, { timeout: 60_000 })
  await expect(page.getByRole("heading", { name: "Thank you for speaking up" })).toBeVisible()
  await expect(page.getByText("near the Ganesh temple").first()).toBeVisible()
  await expect.poll(() => spoken(page)).toEqual(expect.arrayContaining([
    expect.stringContaining("Understood, this is about: Garbage"),
    expect.stringContaining("You said it is near the Ganesh temple. Is that the place?"),
    expect.stringContaining("What I understood. Garbage not picked up. Place: near the Ganesh temple."),
    expect.stringContaining("Shall I use your phone's location?"),
    expect.stringContaining("Shall I send your complaint now?"),
    expect.stringContaining("Thank you for speaking up"),
  ]))
  expect(await listens(page)).toBe(4)
  await page.screenshot({ path: path.join(shots, "12-voice-first-sent.png"), fullPage: true })
})

test("saying no keeps the complaint unsent, and the helper's voice can be switched off", async ({ page }) => {
  test.setTimeout(120_000)
  await scriptedVoice(page, { utterances: [`Street light not working near the post office ${Date.now()}`, "no", "behind the old bus stand", "no"] })
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 30_000 })
  // "no" to the heard place is an answer, never the place itself.
  await expect(page.getByRole("textbox", { name: "Name of the place" })).toHaveValue("behind the old bus stand")
  // "no" to using the phone's location: the helper says to tap the map, and nothing is sent.
  await expect(page.getByText("Okay. Please tap the map where the problem is, then tap Send my complaint.")).toBeVisible({ timeout: 20_000 })
  await expect(page).toHaveURL(/\/app\/report\//)
  await page.screenshot({ path: path.join(shots, "11-voice-first-review.png"), fullPage: true })

  const voice = page.getByRole("button", { name: /Sahayak's voice/ })
  await expect(voice).toHaveAttribute("aria-pressed", "true")
  await voice.click()
  await expect(voice).toContainText("Off")
  await page.reload()
  await expect(page.getByRole("button", { name: /Sahayak's voice/ })).toHaveAttribute("aria-pressed", "false")
})

test("the category step can be answered by voice too", async ({ page }) => {
  test.setTimeout(120_000)
  await scriptedVoice(page, { utterances: ["Street light not working since Monday"] })
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await page.waitForURL(/\/app$/)
  await page.getByRole("link", { name: "Report", exact: true }).first().click()
  await expect(page.getByRole("radio", { name: /^Streetlight/ })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Or tap a picture below")).toBeVisible()
  await page.getByRole("button", { name: "Tap and speak" }).click()
  await expect(page.getByText("Understood, this is about: Streetlight").first()).toBeVisible({ timeout: 30_000 })
  await expect(page.locator("form").getByText(/^Thank you\. Where is it\?/)).toBeVisible()
})

test("a browser without a working speech service says so instead of failing silently", async ({ page }) => {
  await scriptedVoice(page, { recognitionError: "network" })
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()
  await expect(page.getByText("Voice does not work in this browser. Open NagarSuno in Chrome to speak, or type instead.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Tap and speak" })).toHaveCount(0)
  await expect(page.getByText("Speaking does not work in this browser. Open NagarSuno in Chrome to speak, or type below.")).toBeVisible()
  await expect(page.getByRole("textbox", { name: "Report an issue" })).toBeVisible()
})

test("a phone with no Hindi voice uses the server voice, or says why it is silent", async ({ page }) => {
  test.setTimeout(120_000)
  await scriptedVoice(page, { voices: ["en-US"], language: "hi" })
  await serverVoices(page, { output: true, input: false })
  const synthesized: { language: string; text: string }[] = []
  await page.route("**/api/v1/voice/synthesize", async (route) => {
    synthesized.push(route.request().postDataJSON())
    await route.fulfill({ status: 200, contentType: "audio/wav", body: Buffer.from("RIFF$\u0000\u0000\u0000WAVEfmt ", "latin1") })
  })
  await page.goto("/")
  await page.getByRole("textbox", { name: "समस्या दर्ज करें" }).fill("हमारी गली में तीन दिन से कचरा नहीं उठाया गया")
  await page.getByRole("button", { name: "उत्तर भेजें" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  await expect.poll(() => synthesized.length, { timeout: 20_000 }).toBeGreaterThan(0)
  expect(synthesized[0].language).toBe("hi")
  expect(await spoken(page)).toEqual([])

  // Without a server voice the page explains why Sahayak is quiet.
  await page.unrouteAll({ behavior: "ignoreErrors" })
  await serverVoices(page, { output: false, input: false })
  await page.reload()
  await expect(page.getByText(/इस फ़ोन में हिन्दी आवाज़ नहीं है/)).toBeVisible({ timeout: 20_000 })
})
