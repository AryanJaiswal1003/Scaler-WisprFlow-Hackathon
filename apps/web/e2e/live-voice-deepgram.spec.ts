import { expect, test, type Page } from "@playwright/test"

test.describe("Deepgram live voice", () => {
  test.skip(process.env.NAGARSUNO_DEEPGRAM_E2E !== "1", "Set NAGARSUNO_DEEPGRAM_E2E=1 with a Deepgram-enabled backend to run this live-provider journey.")
  test.skip(!process.env.NAGARSUNO_FAKE_AUDIO, "Set NAGARSUNO_FAKE_AUDIO to a WAV file containing the word pothole.")

  async function signIn(page: Page) {
    const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
    const credentials = { email: `deepgram-browser-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`, password: "test-password" }
    const registered = await page.request.post(`${apiBase}/api/v1/auth/register`, { data: credentials })
    expect(registered.status()).toBe(201)
    const session = await page.request.post(`${apiBase}/api/v1/auth/login`, { data: credentials })
    expect(session.status()).toBe(200)
    const { refresh_token } = await session.json() as { refresh_token: string }
    await page.addInitScript((token) => sessionStorage.setItem("nagarsuno.refresh", token), refresh_token)
  }

  async function stopAndExpectPothole(page: Page) {
    await expect(page.getByRole("button", { name: "Stop and transcribe" })).toBeVisible()
    await page.waitForTimeout(1500)
    await page.getByRole("button", { name: "Stop and transcribe" }).click()
    await expect(page.getByRole("radio", { name: "Pothole" })).toBeChecked({ timeout: 60_000 })
    await page.getByRole("button", { name: "Send answer" }).click()
    await expect(page.locator("form").getByText(/Please describe the issue/i)).toBeVisible({ timeout: 60_000 })
  }

  async function startRecording(page: Page) {
    const stop = page.getByRole("button", { name: "Stop and transcribe" })
    if (await stop.isVisible().catch(() => false)) return
    const record = page.getByRole("button", { name: "Record answer" })
    await expect(record).toBeVisible()
    await record.evaluate((button) => (button as HTMLButtonElement).click())
  }

  test("citizen can start microphone dictation from the home composer", async ({ page }) => {
    test.setTimeout(180_000)
    await signIn(page)

    await page.goto("/app")
    const composer = page.locator("#home-report-text")
    await expect(composer).toBeVisible({ timeout: 30_000 })
    await page.getByRole("button", { name: "Start live voice" }).click()
    await expect(page.getByRole("button", { name: "Stop and transcribe" })).toBeVisible({ timeout: 30_000 })
    await page.waitForTimeout(1500)
    await page.getByRole("button", { name: "Stop and transcribe" }).click()
    await expect(composer).toHaveValue(/pothole/i, { timeout: 60_000 })
    await expect(page.getByRole("button", { name: "Send answer" })).toBeVisible()
  })

  test("citizen can answer the category prompt through microphone audio", async ({ page }) => {
    test.setTimeout(180_000)
    await signIn(page)

    await page.goto("/app/report?mode=simulation")
    await expect(page.getByRole("button", { name: "Start guided report" })).toBeEnabled({ timeout: 30_000 })
    await page.getByRole("button", { name: "Start guided report" }).click()
    await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

    await expect(page.getByText("Live speech uses your microphone and Deepgram transcription").first()).toBeVisible({ timeout: 30_000 })
    await page.getByRole("button", { name: "Start live voice" }).click()
    await expect(page.getByText(/Voice session: Connected/i)).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText(/Audio processed: Yes/i)).toBeVisible()

    await startRecording(page)
    await stopAndExpectPothole(page)
  })
})
