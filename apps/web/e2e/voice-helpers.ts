import type { Page } from "@playwright/test"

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
