import { expect, test, type Page } from "@playwright/test"
import { mkdirSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

// Voice-first journey with no typing and no Send taps. The browser's speech
// recognition and speech synthesis are replaced by a scripted microphone and
// a recording speaker, so the app's real hands-free loop runs end to end
// against the real API: speak → helper answers aloud → listens again → "yes".

const here = path.dirname(fileURLToPath(import.meta.url))
const shots = path.resolve(here, "../../../artifacts/frontend/redesign")
mkdirSync(shots, { recursive: true })

async function scriptedVoice(page: Page, utterances: string[]) {
  await page.addInitScript((script: string[]) => {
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
        getVoices() { return [] },
      },
    })
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
  }, utterances)
}

const spoken = (page: Page) => page.evaluate(() => (window as unknown as { __spoken: string[] }).__spoken)

test("a citizen reports by voice alone and the helper talks back", async ({ page }) => {
  test.setTimeout(120_000)
  const words = `Garbage is piled up near the Ganesh temple, nobody has collected it for a week ${Date.now()}`
  await scriptedVoice(page, [words, "yes"])
  await page.goto("/")

  // One big button, first on the page: tap and speak. No Send tap is needed.
  await page.getByRole("button", { name: "Tap and speak" }).click()

  // The helper says its reply aloud, listens again by itself, and hears "yes" for the place.
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByLabel("Name of the place")).toHaveValue("near the Ganesh temple")
  await expect.poll(() => spoken(page)).toEqual(expect.arrayContaining([
    expect.stringContaining("Understood, this is about: Garbage"),
    expect.stringContaining("You said it is near the Ganesh temple. Is that the place?"),
    expect.stringContaining("What I understood. Garbage not picked up. Place: near the Ganesh temple."),
  ]))
  expect(await page.evaluate(() => (window as unknown as { __listens: number }).__listens)).toBe(2)
  await page.screenshot({ path: path.join(shots, "11-voice-first-review.png"), fullPage: true })

  // The helper's voice can be switched off and stays off on this device.
  const voice = page.getByRole("button", { name: /Sahayak's voice/ })
  await expect(voice).toHaveAttribute("aria-pressed", "true")
  await voice.click()
  await expect(voice).toHaveAttribute("aria-pressed", "false")
  await expect(voice).toContainText("Off")
  await page.reload()
  await expect(page.getByRole("button", { name: /Sahayak's voice/ })).toHaveAttribute("aria-pressed", "false")
})

test("saying no to the suggested place asks for the place, and the next answer is used", async ({ page }) => {
  test.setTimeout(120_000)
  await scriptedVoice(page, [`Street light not working near the post office ${Date.now()}`, "no", "behind the old bus stand"])
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 30_000 })
  // "no" was understood as an answer, not saved as the place.
  await expect(page.getByLabel("Name of the place")).toHaveValue("behind the old bus stand")
  await expect.poll(() => spoken(page)).toEqual(expect.arrayContaining([
    expect.stringContaining("Thank you. Where is it? Name a road, shop, school or temple nearby."),
  ]))
})
