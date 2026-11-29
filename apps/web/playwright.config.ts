import { defineConfig } from "@playwright/test"

const baseURL = process.env.NAGARSUNO_WEB_URL ?? "http://127.0.0.1:5173"
const fakeAudio = process.env.NAGARSUNO_FAKE_AUDIO
const extraHTTPHeaders = process.env.NAGARSUNO_NGROK_SKIP_WARNING === "1"
  ? { "ngrok-skip-browser-warning": "true" }
  : undefined

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [["list"], ["html", { open: "never", outputFolder: "../../artifacts/playwright-report" }]],
  use: {
    baseURL,
    channel: process.env.NAGARSUNO_PLAYWRIGHT_CHANNEL || undefined,
    extraHTTPHeaders,
    launchOptions: {
      // Any installed Chromium-based browser works when Playwright's own
      // download is unavailable (e.g. NAGARSUNO_PLAYWRIGHT_EXECUTABLE=/Applications/Brave Browser.app/...).
      executablePath: process.env.NAGARSUNO_PLAYWRIGHT_EXECUTABLE || undefined,
      args: fakeAudio ? [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        `--use-file-for-fake-audio-capture=${fakeAudio}`,
      ] : [],
    },
    trace: process.env.NAGARSUNO_PLAYWRIGHT_TRACE === "1" ? "retain-on-failure" : "off",
    screenshot: "only-on-failure",
    video: "off",
  },
  outputDir: "../../artifacts/playwright-output",
})
