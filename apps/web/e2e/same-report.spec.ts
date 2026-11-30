import { expect, test, type APIRequestContext, type Page } from "@playwright/test"
import { listens, scriptedVoice, spoken, voiceDiagnostics } from "./voice-helpers"

// "Has someone reported this already?" on the review screen. The photo match itself
// needs Azure AI Vision, so the related-reports answer is stubbed with a likely match;
// the earlier report is real, and sending links to it through the real API.

const API = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
const QUESTION = "A report near here, 3 days ago: Hole in the road. Its photo looks like yours. Is it the same problem?"

async function demoCitizen(request: APIRequestContext, demoGroupId: string) {
  const response = await request.post(`${API}/api/v1/auth/demo`, { data: { persona: "citizen", group_id: demoGroupId } })
  expect(response.ok()).toBeTruthy()
  const session = await response.json() as { access_token: string; refresh_token: string }
  return { session, headers: { Authorization: `Bearer ${session.access_token}` } }
}

/** An earlier public pothole report at the same spot; returns its issue id. */
async function earlierReport(request: APIRequestContext, headers: Record<string, string>) {
  const draft = await (await request.post(`${API}/api/v1/complaint-drafts`, { headers, data: { category: "pothole", description: `Pothole by the bus stop ${Date.now()}`, location: "MG Road bus stop", latitude: 12.9752, longitude: 77.6069, location_source: "gps", location_uncertainty_m: 20, public_issue: true } })).json()
  expect((await request.post(`${API}/api/v1/complaint-drafts/${draft.id}/confirm?version=${draft.version}`, { headers })).ok()).toBeTruthy()
  const created = await request.post(`${API}/api/v1/cases`, { headers: { ...headers, "Idempotency-Key": `earlier-${Date.now()}` }, data: { draft_id: draft.id } })
  expect(created.status()).toBe(201)
  const detail = await (await request.get(`${API}/api/v1/cases/${(await created.json()).id}`, { headers })).json()
  return detail.issue.id as string
}

/** Answer the related-reports check with a likely match on the earlier report. */
async function likelyMatch(page: Page, issueId: string) {
  const reportedAt = new Date(Date.now() - 3 * 24 * 3600 * 1000).toISOString()
  await page.route("**/api/v1/complaint-drafts/*/related-issues*", async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    body.likely_same = { issue_id: issueId, category: "pothole", reported_at: reportedAt, match: "photo", yours: false }
    await route.fulfill({ response, json: body })
  })
}

/** The JSON body of the request that creates the complaint. */
function caseRequest(page: Page) {
  return page.waitForRequest((request) => request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/cases", { timeout: 90_000 }).then((request) => request.postDataJSON() as { draft_id: string; same_as_issue_id?: string })
}

test.beforeEach(async ({ page }) => {
  await page.context().grantPermissions(["geolocation"])
  await page.context().setGeolocation({ latitude: 12.9753, longitude: 77.6070, accuracy: 20 })
})

test.afterEach(async ({ page }, testInfo) => voiceDiagnostics(page, testInfo))

test("tapping yes joins the new complaint to the earlier report", async ({ page, request }) => {
  test.setTimeout(150_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await demoCitizen(request, demoGroupId)
  const issueId = await earlierReport(request, citizen.headers)
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.voiceReplies", "off")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await likelyMatch(page, issueId)
  await page.goto("/")
  await page.getByRole("textbox", { name: "Report an issue" }).fill(`Big pothole near the MG Road bus stop, it is getting deeper ${Date.now()}`)
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  const placeButton = page.getByRole("button", { name: "Yes, that is the place" })
  if (await placeButton.count()) {
    await placeButton.click({ timeout: 30_000 })
  } else {
    await page.getByLabel("Your answer").fill("MG Road bus stop")
    await page.getByRole("button", { name: "Send answer" }).click()
  }
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 20_000 })
  await page.getByRole("button", { name: "Use my location" }).click()

  const card = page.getByRole("region", { name: "Has someone reported this already?" })
  await expect(card).toBeVisible({ timeout: 20_000 })
  await expect(card.getByText(QUESTION)).toBeVisible()
  await card.getByRole("button", { name: "Yes, it is the same" }).click()
  await expect(card.getByText(/your report will be joined to that one/)).toBeVisible()

  const sent = caseRequest(page)
  await page.getByRole("button", { name: "Send my complaint" }).click()
  await page.getByRole("button", { name: "Yes, send my complaint" }).click()
  expect((await sent).same_as_issue_id).toBe(issueId)
  await page.waitForURL(/\/app\/complaints\//, { timeout: 30_000 })

  // The link is recorded on the new complaint; the two reports are not merged.
  const caseId = new URL(page.url()).pathname.split("/").pop()
  const timelineResponse = await request.get(`${API}/api/v1/cases/${caseId}/timeline`, { headers: citizen.headers })
  expect(timelineResponse.ok(), await timelineResponse.text()).toBeTruthy()
  const timeline = await timelineResponse.json() as unknown
  expect(Array.isArray(timeline)).toBeTruthy()
  expect((timeline as Array<{ kind: string }>).map((event) => event.kind)).toContain("issue.linked")
})

test("by voice: Sahayak asks, and a spoken no keeps the reports apart", async ({ page, request }) => {
  test.setTimeout(150_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await demoCitizen(request, demoGroupId)
  const issueId = await earlierReport(request, citizen.headers)
  // The sentence, "yes" to the place, "yes" to the phone's location, "no" to the earlier report, "yes" to sending.
  await scriptedVoice(page, { utterances: [`Pothole near the MG Road bus stop is getting bigger ${Date.now()}`, "yes", "yes", "no", "yes"] })
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await likelyMatch(page, issueId)
  const sent = caseRequest(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()
  await page.waitForURL(/\/app\/complaints\//, { timeout: 60_000 })
  expect((await sent).same_as_issue_id).toBeUndefined()
  await expect.poll(() => spoken(page)).toEqual(expect.arrayContaining([
    expect.stringContaining(`${QUESTION} Say yes or no.`),
    expect.stringContaining("Shall I send your complaint now?"),
  ]))
  expect(await listens(page)).toBe(5)
})

test("by voice: a spoken yes joins it", async ({ page, request }) => {
  test.setTimeout(150_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await demoCitizen(request, demoGroupId)
  const issueId = await earlierReport(request, citizen.headers)
  await scriptedVoice(page, { utterances: [`Pothole near the MG Road bus stop, water collects in it ${Date.now()}`, "yes", "yes", "haan", "yes"] })
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await likelyMatch(page, issueId)
  const sent = caseRequest(page)
  await page.goto("/")
  await page.getByRole("button", { name: "Tap and speak" }).click()
  expect((await sent).same_as_issue_id).toBe(issueId)
  await page.waitForURL(/\/app\/complaints\//, { timeout: 60_000 })
})

test("sending without answering asks the question first", async ({ page, request }) => {
  test.setTimeout(150_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await demoCitizen(request, demoGroupId)
  const issueId = await earlierReport(request, citizen.headers)
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.voiceReplies", "off")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await likelyMatch(page, issueId)
  await page.goto("/")
  await page.getByRole("textbox", { name: "Report an issue" }).fill(`Pothole near the MG Road bus stop, two bikes slipped ${Date.now()}`)
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  const placeButton = page.getByRole("button", { name: "Yes, that is the place" })
  if (await placeButton.count()) {
    await placeButton.click({ timeout: 30_000 })
  } else {
    await page.getByLabel("Your answer").fill("MG Road bus stop")
    await page.getByRole("button", { name: "Send answer" }).click()
  }
  await page.getByRole("button", { name: "Use my location" }).click()
  await expect(page.getByRole("region", { name: "Has someone reported this already?" })).toBeVisible({ timeout: 20_000 })
  await page.getByRole("button", { name: "Send my complaint" }).click()
  // The send bar asks first; "No" then shows the usual confirmation, and nothing is linked.
  await expect(page.getByRole("button", { name: "Yes, send my complaint" })).toHaveCount(0)
  await page.getByRole("button", { name: "No, this is different" }).last().click()
  const sent = caseRequest(page)
  await page.getByRole("button", { name: "Yes, send my complaint" }).click()
  expect((await sent).same_as_issue_id).toBeUndefined()
  await page.waitForURL(/\/app\/complaints\//, { timeout: 30_000 })
})

test("a photo without consent offers the check in one tap, asking for both consents", async ({ page, request }) => {
  test.setTimeout(150_000)
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const citizen = await demoCitizen(request, demoGroupId)
  await page.addInitScript(({ groupId, refresh }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.voiceReplies", "off")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", refresh)
  }, { groupId: demoGroupId, refresh: citizen.session.refresh_token })
  await page.route("**/api/v1/system/capabilities", async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    body.semantic_matching.same_report = { available: true, provider: "azure_foundry", vision_model: "gpt-4.1-mini", judge_model: "DeepSeek-V4-Pro", requires_consent: ["EXTERNAL_IMAGE_PROCESSING", "EXTERNAL_LANGUAGE_MODEL_PROCESSING"] }
    await route.fulfill({ response, json: body })
  })
  const granted: string[] = []
  await page.route("**/api/v1/users/me/consents", async (route) => {
    try {
      if (route.request().method() === "POST") granted.push(route.request().postDataJSON().purpose)
      await route.continue()
    } catch {
      // The browser may be closing while a late request is still in-flight; ignore teardown races.
    }
  })
  await page.goto("/")
  await page.getByRole("textbox", { name: "Report an issue" }).fill(`Pothole near the MG Road bus stop, deep and wide ${Date.now()}`)
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  const placeButton = page.getByRole("button", { name: "Yes, that is the place" })
  if (await placeButton.count()) {
    await placeButton.click({ timeout: 30_000 })
  } else {
    await page.getByLabel("Your answer").fill("MG Road bus stop")
    await page.getByRole("button", { name: "Send answer" }).click()
  }
  await expect(page.getByRole("heading", { name: "Check your report" })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole("region", { name: "Check if someone already reported this?" })).toHaveCount(0)
  await page.getByLabel("Upload photograph").setInputFiles({ name: "pothole.png", mimeType: "image/png", buffer: Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex") })
  await page.getByLabel(/Keep my photo private/).check()
  await page.getByRole("button", { name: "Add this photo" }).click()
  const offer = page.getByRole("region", { name: "Check if someone already reported this?" })
  await expect(offer).toBeVisible({ timeout: 20_000 })
  await expect(offer.getByText(/Your photo and what you wrote are sent to Microsoft Azure/)).toBeVisible()
  const before = granted.length  // starting the report already recorded conversation storage
  const posted = Promise.all([
    page.waitForResponse((response) => response.url().includes("/api/v1/users/me/consents") && response.request().method() === "POST"),
    page.waitForResponse((response) => response.url().includes("/api/v1/users/me/consents") && response.request().method() === "POST"),
  ])
  await offer.getByRole("button", { name: "Yes, check" }).click()
  await posted
  await expect.poll(() => granted.slice(before).sort()).toEqual(["EXTERNAL_IMAGE_PROCESSING", "EXTERNAL_LANGUAGE_MODEL_PROCESSING"])
})
