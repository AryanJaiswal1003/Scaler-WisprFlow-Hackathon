import { expect, test, type APIRequestContext, type Page } from "@playwright/test"

// End-to-end journey for a first-time, low-literacy citizen on the redesigned
// UI, driven through the real browser and the real API (no mocks):
// speak/type in own words → category inferred → where → pin → photo →
// explicit send → officer works it → citizen says "not fixed" → escalated.

const API = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
const photo = Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex")

async function token(request: APIRequestContext, persona: "citizen" | "officer", demoGroupId: string) {
  const response = await request.post(`${API}/api/v1/auth/demo`, { data: { persona, group_id: demoGroupId } })
  expect(response.ok(), `demo login ${persona}: ${response.status()} ${await response.text()}`).toBeTruthy()
  const session = await response.json() as { access_token: string; refresh_token: string }
  return { session, headers: { Authorization: `Bearer ${session.access_token}` } }
}

/** Officer side, through the public API: complete tasks in dependency order, respond. */
async function officerFinishesWork(request: APIRequestContext, caseId: string, demoGroupId: string, citizenHeaders: Record<string, string>) {
  const officer = await token(request, "officer", demoGroupId)
  const detail = await (await request.get(`${API}/api/v1/cases/${caseId}`, { headers: citizenHeaders })).json()
  const tasks: { id: string; key: string; depends_on: string | null }[] = detail.tasks
  expect(tasks.length).toBeGreaterThan(0)
  const done = new Set<string>()
  for (let round = 0; round < tasks.length && done.size < tasks.length; round += 1) {
    for (const task of tasks) {
      if (done.has(task.key) || (task.depends_on && !done.has(task.depends_on))) continue
      const completed = await request.post(`${API}/api/v1/tasks/${task.id}/complete`, { headers: officer.headers, data: { note: "Inspected and repaired" } })
      expect(completed.ok(), await completed.text()).toBeTruthy()
      done.add(task.key)
    }
  }
  expect(done.size).toBe(tasks.length)
  const response = await request.post(`${API}/api/v1/cases/${caseId}/official-responses`, { headers: officer.headers, data: { text: "The pothole was filled on Tuesday." } })
  expect(response.ok(), await response.text()).toBeTruthy()
}

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
}

test("a citizen reports in their own words, sends it, and disputes an unfinished fix", async ({ page, request }, testInfo) => {
  test.setTimeout(240_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await token(request, "citizen", demoGroupId)
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await page.context().grantPermissions(["geolocation"])
  await page.context().setGeolocation({ latitude: 12.9752, longitude: 77.6069, accuracy: 25 })

  // 1. Landing: plain promise, one box, labelled voice + photo + send.
  await page.goto("/")
  await expect(page.getByRole("heading", { level: 1, name: "Tell us what is broken. We help get it fixed." })).toBeVisible()
  await expect(page.getByRole("button", { name: "Tap and speak" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Send answer" })).toBeDisabled()
  const words = `Big pothole near the MG Road bus stop, two bikes fell last week ${Date.now()}`
  await page.getByRole("textbox", { name: "Report an issue" }).fill(words)
  await page.screenshot({ path: testInfo.outputPath("01-landing.png"), fullPage: true })
  await page.getByRole("button", { name: "Send answer" }).click()

  // 2. The sentence is kept and the category is understood without a menu.
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  await expect(page.getByText(words)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText("Understood, this is about: Pothole")).toBeVisible()
  await expect(page.getByText("What problem do you want to tell us about?")).toHaveCount(0)
  await expect(page.locator("[aria-current=step]")).toContainText("Where")
  // The helper talks like a person: says who it is (honestly), cares, and points to 112 when someone fell.
  await expect(page.getByText(/I am Sahayak, the NagarSuno helper\. I am a computer program, not a person\./)).toBeVisible()
  await expect(page.getByText("A hole like that can hurt someone. Thank you for telling us.")).toBeVisible()
  await expect(page.getByText(/If anyone needs help right now, call 112 first\./)).toBeVisible()

  // 3. Where: the place was already said, so it is offered back instead of asked again.
  await expect(page.getByText("You said it is near the MG Road bus stop. Is that the place?").first()).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath("10-helper-conversation.png"), fullPage: true })
  await page.getByRole("button", { name: "Yes, that is the place" }).click()
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator("[aria-current=step]")).toContainText("Check")
  await expect(page.getByText("Please add a pin on the map so the officer can find it.")).toBeVisible()
  const readBack = page.getByRole("region", { name: "What I understood" })
  await expect(readBack).toContainText("Hole in the road. Place: near the MG Road bus stop.")
  await expect(page.getByRole("button", { name: "Send my complaint" })).toBeDisabled()
  await page.getByRole("button", { name: "Use my location" }).click()
  await expect(page.getByText("Location added")).toBeVisible()

  // 4. A private photo, with explicit consent.
  await page.getByLabel("Upload photograph").setInputFiles({ name: "pothole.png", mimeType: "image/png", buffer: photo })
  await page.getByRole("button", { name: "Add this photo" }).click()
  await expect(page.getByRole("alert")).toContainText("tick the box")
  await page.getByLabel(/Keep my photo private/).check()
  await page.getByRole("button", { name: "Add this photo" }).click()
  await expect(page.getByRole("button", { name: "Remove photo" })).toBeVisible({ timeout: 20_000 })
  await page.screenshot({ path: testInfo.outputPath("02-check-your-report.png"), fullPage: true })

  // 5. Explicit approval: nothing is sent until "Yes, send my complaint".
  await page.getByRole("button", { name: "Send my complaint" }).click()
  await expect(page.getByText("Ready to send?")).toBeVisible()
  await page.getByRole("button", { name: "Yes, send my complaint" }).click()
  await page.waitForURL(/\/app\/complaints\//, { timeout: 30_000 })
  const caseId = page.url().split("/").pop()!
  await expect(page.getByRole("heading", { level: 1, name: words })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Thank you for speaking up" })).toBeVisible()
  await expect(page.getByText("Where is my complaint?")).toBeVisible()
  await expect(page.locator("[aria-current=step]")).toContainText("With officer")
  await page.screenshot({ path: testInfo.outputPath("03-complaint-sent.png"), fullPage: true })

  // 6. Home lists it with a plain next step.
  await page.getByRole("link", { name: "Home" }).first().click()
  const card = page.getByRole("listitem").filter({ hasText: words })
  await expect(card).toBeVisible()
  await expect(card.getByText("Waiting for an officer to take it up")).toBeVisible()

  // 7. The office works it (via the real API) and the citizen is asked to check.
  await officerFinishesWork(request, caseId, demoGroupId, citizen.headers)
  await page.reload()
  // The demo citizen is shared with other specs, so assert on this complaint, not a global count.
  await expect(page.getByRole("tab", { name: /Needs you/ })).toContainText(/[1-9]/, { timeout: 20_000 })
  await page.getByRole("tab", { name: /Needs you/ }).click()
  await expect(card).toBeVisible()
  await expect(card.getByText("Work is reported done. Please check if it is fixed.")).toBeVisible()
  await card.getByRole("link", { name: /Is it fixed\?/ }).click()
  await expect(page.getByRole("heading", { name: "Is it fixed?" })).toBeVisible()
  await expect(page.getByText("“The pothole was filled on Tuesday.”")).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath("04-is-it-fixed.png"), fullPage: true })

  // 8. "No, not fixed" records a dispute against the reviewed assessment.
  await page.getByRole("button", { name: "No, not fixed" }).click()
  await page.getByRole("textbox", { name: "What should be recorded?" }).fill("Still a deep hole, only gravel was thrown in.")
  await page.getByRole("button", { name: "I do not accept this response" }).click()
  await expect(page.getByText("Sent for a higher review").first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole("heading", { name: "Is it fixed?" })).toHaveCount(0)
  const feedbackResponse = await request.get(`${API}/api/v1/cases/${caseId}/feedback`, { headers: citizen.headers })
  expect(feedbackResponse.status(), await feedbackResponse.text()).toBe(200)
  const feedback = await feedbackResponse.json()
  expect(feedback.at(-1)).toMatchObject({ decision: "DISPUTED", comment: "Still a deep hole, only gravel was thrown in." })
})

test("a Hindi speaker can report in Hindi and the category is understood", async ({ page }, testInfo) => {
  test.setTimeout(120_000)
  await page.addInitScript(() => { localStorage.setItem("nagarsuno.interface", "hi"); sessionStorage.setItem("nagarsuno.interface", "hi") })
  await page.goto("/")
  await expect(page.getByRole("heading", { level: 1, name: "बताइए क्या खराब है। हम उसे ठीक करवाने में मदद करेंगे।" })).toBeVisible()
  await expect(page.locator("html")).toHaveAttribute("lang", "hi")
  await page.getByRole("textbox", { name: "समस्या दर्ज करें" }).fill("हमारी गली में तीन दिन से कचरा नहीं उठाया गया, बहुत बदबू है")
  await page.getByRole("button", { name: "उत्तर भेजें" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  await expect(page.getByText("समझ गया। समस्या:")).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole("button", { name: "सुनें" }).first()).toBeVisible()
  await expect(page.locator("[aria-current=step]")).toContainText("कहाँ")
  await page.screenshot({ path: testInfo.outputPath("05-hindi-report.png"), fullPage: true })
})

test("phones get a bottom tab bar, big targets and no sideways scrolling", async ({ browser }, testInfo) => {
  test.setTimeout(120_000)
  const context = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const page = await context.newPage()
  await page.addInitScript(() => { localStorage.setItem("nagarsuno.interface", "kn"); sessionStorage.setItem("nagarsuno.interface", "kn") })
  await page.goto("/")
  await noHorizontalOverflow(page)
  await page.screenshot({ path: testInfo.outputPath("06-mobile-landing-kannada.png"), fullPage: true })
  await page.getByRole("button", { name: "ನಾಗರಿಕರಾಗಿ ಪ್ರವೇಶ" }).click()
  await page.waitForURL(/\/app$/, { timeout: 30_000 })
  const tabs = page.getByRole("navigation", { name: /·$/ })
  await expect(tabs).toBeVisible()
  for (const name of ["ಮುಖಪುಟ", "ದೂರು", "ನಕ್ಷೆ", /ಮಾಹಿತಿ/]) await expect(tabs.getByRole("link", { name })).toBeVisible()
  const smallest = await tabs.getByRole("link").evaluateAll((links) => Math.min(...links.map((link) => link.getBoundingClientRect().height)))
  expect(smallest).toBeGreaterThanOrEqual(44)
  await expect(page.getByRole("heading", { level: 1, name: "ಇಂದು ಏನನ್ನು ಸರಿಪಡಿಸಬೇಕು?" })).toBeVisible()
  await noHorizontalOverflow(page)
  await page.screenshot({ path: testInfo.outputPath("07-mobile-home-kannada.png") })
  await context.close()
})
