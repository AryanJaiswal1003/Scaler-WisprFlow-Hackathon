import { expect, test } from "@playwright/test"

const evidencePng = Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex")

test("public landing composer uses chatbox controls and preserves typed text after citizen entry", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })

  await page.goto("/")
  await page.getByLabel("Interface language").selectOption("hi")
  await expect(page.locator("html")).toHaveAttribute("lang", "hi")
  await expect(page.getByRole("button", { name: "नागरिक के रूप में प्रवेश" })).toBeVisible()
  await expect.poll(() => page.evaluate(() => localStorage.getItem("nagarsuno.interface"))).toBe("hi")
  await page.getByLabel("इंटरफ़ेस भाषा").selectOption("en")
  await expect(page.locator("html")).toHaveAttribute("lang", "en")
  const landingComposer = page.locator("#landing-report-text")
  await expect(landingComposer).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Guided report flow is available until live speech is configured.")).toBeVisible()
  await expect(page.getByText("Evidence upload and basic photo checks are available.")).toBeVisible()
  await expect(page.getByText("Department routing is marked for officer review.")).toBeVisible()
  await expect(page.getByText("Escalation export is available; official submission needs a configured destination.")).toBeVisible()
  await expect(page.getByText(/local prototype/i)).toHaveCount(0)
  await expect(page.getByText(/Demonstration entry/i)).toHaveCount(0)
  await expect(page.getByText("Nothing on this site is sent to a government office.")).toBeVisible()
  await expect(page.getByText(/No speech provider configured/i)).toHaveCount(0)
  await expect(page.getByText("Photographs can be checked for size. They are not classified.")).toHaveCount(0)
  const landingVoiceButton = page.getByRole("button", { name: /^(Start live voice|Live speech is not available\.)$/ })
  await expect(landingVoiceButton).toBeVisible()
  await expect(landingVoiceButton.locator('[data-voice-icon="guided"]')).toHaveCount(1)
  await expect(page.getByRole("button", { name: "Send answer" })).toHaveCount(0)

  const typedReport = "Broken streetlight beside the park entrance."
  await landingComposer.fill(typedReport)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app$/, { timeout: 30_000 })
  await expect(page.locator("#home-report-text")).toHaveValue(typedReport)
  const citizenNav = page.getByRole("navigation", { name: "NagarSuno" })
  await expect(citizenNav.getByRole("link", { name: "Report an issue" })).toBeVisible()
  await expect(citizenNav.getByRole("link", { name: "Map" })).toBeVisible()
})

test("home composer shows mic beside send and carries typed text into report flow", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })

  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { refresh_token: string }
  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", "en")
  }, session.refresh_token)

  await page.goto("/app")
  const citizenNav = page.getByRole("navigation", { name: "NagarSuno" })
  await expect(citizenNav.getByRole("link", { name: "Report an issue" })).toBeVisible({ timeout: 30_000 })
  await expect(citizenNav.getByRole("link", { name: /^Notifications/ })).toBeVisible()
  const homeComposer = page.locator("#home-report-text")
  await expect(homeComposer).toBeVisible({ timeout: 30_000 })
  const homeVoiceButton = page.getByRole("button", { name: /^(Start live voice|Start guided report)$/ })
  await expect(homeVoiceButton).toBeVisible()
  await expect(homeVoiceButton.locator('[data-voice-icon="guided"]')).toHaveCount(1)
  await expect(page.getByRole("button", { name: "Send answer" })).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)

  const typedReport = "The road surface is broken beside the bus stop."
  await homeComposer.fill(typedReport)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await expect(page.getByRole("button", { name: /^(Start live voice|Start guided report)$/ })).toBeVisible()
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

  await page.getByRole("radio", { name: "Pothole" }).check()
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/Please describe the issue/i)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByLabel("Your answer")).toHaveValue(typedReport)
})

test("home plus menu carries a selected photo into the draft evidence uploader", async ({ page }) => {
  test.setTimeout(180_000)
  await page.setViewportSize({ width: 390, height: 844 })

  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { refresh_token: string }
  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", "en")
  }, session.refresh_token)

  await page.goto("/app")
  await expect(page.locator("#home-report-text")).toBeVisible({ timeout: 30_000 })
  await page.getByRole("button", { name: "Add evidence" }).click()
  await expect(page.getByText("Attach photo")).toBeVisible()
  await page.locator('input[type="file"]').first().setInputFiles({ name: "queued-home-photo.png", mimeType: "image/png", buffer: evidencePng })
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

  await page.getByRole("radio", { name: "Pothole" }).check()
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/Please describe the issue/i)).toBeVisible({ timeout: 30_000 })
  await page.getByLabel("Your answer").fill("The pothole is open and unsafe near the crossing.")
  await expect(page.getByLabel("Your answer")).toHaveValue("The pothole is open and unsafe near the crossing.")
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/Where is the issue/i)).toBeVisible({ timeout: 30_000 })
  await page.getByLabel("Your answer").fill("Near the demonstration market in Bengaluru")
  await expect(page.getByLabel("Your answer")).toHaveValue("Near the demonstration market in Bengaluru")
  await page.getByRole("button", { name: "Send answer" }).click()

  await expect(page.getByRole("heading", { name: "Complaint draft" })).toBeVisible({ timeout: 30_000 })
  await page.getByLabel("Latitude").fill("12.9716")
  await page.getByLabel("Longitude").fill("77.5946")
  await expect(page.getByText("queued-home-photo.png")).toBeVisible({ timeout: 30_000 })
  await page.getByLabel(/I agree to store this evidence file privately/i).check()
  await page.getByText("Upload evidence", { exact: true }).click()
  await expect(page.getByText("image/png").first()).toBeVisible({ timeout: 30_000 })
})

test("mobile report composer keeps accessible mic, send, and attachment controls", async ({ page }) => {
  test.setTimeout(180_000)
  await page.setViewportSize({ width: 390, height: 844 })

  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { refresh_token: string }
  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", "en")
  }, session.refresh_token)

  await page.goto("/app/report?mode=simulation")
  await expect(page.getByText("Guided report mode. No microphone audio is recorded or transcribed.")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/Voice simulation/i)).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Type the report" })).toBeEnabled({ timeout: 30_000 })
  await page.getByRole("button", { name: "Type the report" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

  await page.getByRole("radio", { name: "Pothole" }).check()
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/Please describe the issue/i)).toBeVisible({ timeout: 30_000 })

  const answer = page.getByLabel("Your answer")
  await expect(answer).toBeVisible()
  const reportVoiceButton = page.getByRole("button", { name: /^(Start live voice|Start guided report)$/ })
  await expect(reportVoiceButton).toBeVisible()
  await expect(reportVoiceButton.locator('[data-voice-icon="guided"]')).toHaveCount(1)
  await expect(page.getByRole("button", { name: /sample/i })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Send answer" })).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)

  await answer.fill("The road surface is broken beside the bus stop.")
  await expect(page.getByRole("button", { name: "Send answer" })).toBeVisible()
  await expect(page.getByRole("button", { name: /^(Start live voice|Start guided report)$/ })).toHaveCount(0)
  await page.getByRole("button", { name: "Send answer" }).click()

  await expect(page.locator("form").getByText(/Where is the issue/i)).toBeVisible({ timeout: 30_000 })
  await page.getByLabel("Your answer").fill("Near the demonstration market in Bengaluru")
  await page.getByRole("button", { name: "Send answer" }).click()

  await expect(page.getByRole("heading", { name: "Complaint draft" })).toBeVisible({ timeout: 30_000 })
  await page.getByLabel("Latitude").fill("12.9716")
  await page.getByLabel("Longitude").fill("77.5946")
  await expect(page.getByLabel("How the point was chosen")).toHaveValue("manual")
  await expect(page.getByText("Attach photo")).toBeVisible()
  await expect(page.getByText("Take picture")).toBeVisible()
  await expect(page.getByText("Attach document")).toBeVisible()
  await expect(page.getByText("Attach video")).toBeVisible()
  await expect(page.getByLabel("Upload photograph")).toHaveAttribute("accept", /image\/png/)
  await expect(page.getByLabel("Attach document")).toHaveAttribute("accept", /application\/pdf/)
  await expect(page.getByLabel("Attach video")).toHaveAttribute("accept", /video\/mp4/)
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
})

test("Hindi interface can start backend-backed report intake with localized prompts", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })

  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { refresh_token: string }
  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", "hi")
    localStorage.setItem("nagarsuno.interface", "hi")
  }, session.refresh_token)

  await page.goto("/app/report?mode=simulation")
  await expect(page.locator("html")).toHaveAttribute("lang", "hi")
  await expect(page.getByRole("button", { name: "रिपोर्ट टाइप करें" })).toBeEnabled({ timeout: 30_000 })
  await page.getByRole("button", { name: "रिपोर्ट टाइप करें" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

  await expect(page.locator("form").getByText("विकल्पों में से श्रेणी चुनें।")).toBeVisible({ timeout: 30_000 })
  await page.getByRole("radio", { name: "गड्ढा" }).check()
  await page.getByRole("button", { name: "उत्तर भेजें" }).click()
  await expect(page.locator("form").getByText("कृपया समस्या कम से कम 10 अक्षरों में बताएं।")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByLabel("आपका उत्तर")).toBeVisible()
})
