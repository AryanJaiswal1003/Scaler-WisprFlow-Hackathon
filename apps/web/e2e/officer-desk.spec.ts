import { expect, test, type APIRequestContext } from "@playwright/test"

// Officer desk: plain buckets, one job per card, a clear next step and a big
// "Open this job" action, on desktop and on a phone.
const API = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"

async function headers(request: APIRequestContext, persona: "citizen" | "officer", demoGroupId: string) {
  const response = await request.post(`${API}/api/v1/auth/demo`, { data: { persona, group_id: demoGroupId } })
  expect(response.ok()).toBeTruthy()
  return { Authorization: `Bearer ${(await response.json()).access_token}` }
}

async function jobForDemoOfficer(request: APIRequestContext, description: string, demoGroupId: string) {
  const citizen = await headers(request, "citizen", demoGroupId)
  await headers(request, "officer", demoGroupId)
  const draft = await (await request.post(`${API}/api/v1/complaint-drafts`, { headers: citizen, data: { category: "streetlight", description, location: "Temple road, near the water tank", latitude: 12.9716, longitude: 77.5946, location_source: "user_selected", location_uncertainty_m: 20 } })).json()
  expect((await request.post(`${API}/api/v1/complaint-drafts/${draft.id}/confirm?version=${draft.version}`, { headers: citizen })).ok()).toBeTruthy()
  const created = await request.post(`${API}/api/v1/cases`, { headers: { ...citizen, "Idempotency-Key": `desk-${Date.now()}` }, data: { draft_id: draft.id } })
  expect(created.status(), await created.text()).toBe(201)
  const caseId = (await created.json()).id
  return caseId
}

test("an officer sees each job with a plain next step and can open it", async ({ page, request }, testInfo) => {
  test.setTimeout(120_000)
  const description = `Street light dark for a week near the water tank ${Date.now()}`
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const caseId = await jobForDemoOfficer(request, description, demoGroupId)
  await page.addInitScript((groupId) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
  }, demoGroupId)
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as an officer" }).click()
  await expect(page.getByRole("heading", { level: 1, name: "Officer desk" })).toBeVisible({ timeout: 30_000 })
  for (const bucket of ["Ready to start", "In progress", "Waiting on another job", "Done"]) await expect(page.locator("dt").filter({ hasText: bucket })).toBeVisible()
  await expect(page.getByRole("tab", { name: /^To do/ })).toHaveAttribute("aria-selected", "true")

  const card = page.getByRole("listitem").filter({ hasText: description }).first()
  await expect(card).toBeVisible({ timeout: 30_000 })
  await expect(card.getByText("Streetlight", { exact: true })).toBeVisible()
  await expect(card.getByText(/Acknowledge this task|starts after/i)).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath("08-officer-desk.png"), fullPage: false })

  await page.getByRole("tab", { name: /^Done/ }).click()
  await expect(page.getByRole("listitem").filter({ hasText: description })).toHaveCount(0)
  await page.getByRole("tab", { name: /^To do/ }).click()
  await card.getByRole("link", { name: "Open this job" }).click()
  await expect(page).toHaveURL(new RegExp(`/officer/cases/${caseId}$`))
})

test("the officer desk fits a phone screen", async ({ browser }, testInfo) => {
  test.setTimeout(120_000)
  const context = await browser.newContext({ viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true })
  const page = await context.newPage()
  await page.addInitScript(() => { localStorage.setItem("nagarsuno.interface", "kn"); sessionStorage.setItem("nagarsuno.interface", "kn") })
  await page.goto("/")
  await page.getByRole("button", { name: "ನಾಗರಿಕರಾಗಿ ಪ್ರವೇಶ" }).waitFor()
  await page.getByRole("button", { name: /ಅಧಿಕಾರಿ/ }).first().click()
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page.locator("dt").filter({ hasText: "ಆರಂಭಿಸಲು ಸಿದ್ಧ" })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
  await page.screenshot({ path: testInfo.outputPath("09-officer-desk-mobile-kannada.png") })
  await context.close()
})
