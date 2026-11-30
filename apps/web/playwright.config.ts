import { defineConfig } from "@playwright/test"
import path from "node:path"
import { fileURLToPath } from "node:url"

const baseURL = process.env.NAGARSUNO_WEB_URL ?? "http://127.0.0.1:3000"
const fakeAudio = process.env.NAGARSUNO_FAKE_AUDIO
const extraHTTPHeaders = process.env.NAGARSUNO_NGROK_SKIP_WARNING === "1"
  ? { "ngrok-skip-browser-warning": "true" }
  : undefined

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, "../..")
const parsed = new URL(baseURL)
const startStack = process.env.NAGARSUNO_E2E_START_STACK === "1" && (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost") && parsed.port === "3000"

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [["list"], ["html", { open: "never", outputFolder: "../../artifacts/playwright-report" }]],
  ...(startStack ? {
    webServer: {
      cwd: repoRoot,
      command: "docker compose up --build -d",
      url: baseURL,
      reuseExistingServer: true,
      timeout: 240_000,
    },
  } : {}),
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
