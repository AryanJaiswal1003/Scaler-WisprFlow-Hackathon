import { test } from "@playwright/test"
import { liveSpeechJourney, speechWithPause } from "./voice-helpers"

// Opt-in: calls the real Deepgram service through the API. Run with a Deepgram-enabled
// backend (scripts/run-api.sh) and NAGARSUNO_DEEPGRAM_E2E=1. The audio is a synthetic
// Hindi voice saying one civic complaint, played through Chromium's fake microphone.
test.skip(process.env.NAGARSUNO_DEEPGRAM_E2E !== "1", "Set NAGARSUNO_DEEPGRAM_E2E=1 with a Deepgram-enabled backend.")

test.use({
  launchOptions: {
    executablePath: process.env.NAGARSUNO_PLAYWRIGHT_EXECUTABLE || undefined,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", `--use-file-for-fake-audio-capture=${speechWithPause("speech-hi.wav")}`],
  },
})

test("Hindi speech is heard by Deepgram and starts the report", async ({ page }) => {
  test.setTimeout(120_000)
  await liveSpeechJourney(page, { language: "hi", button: "दबाकर बोलें", heard: /कचरा/ })
})
