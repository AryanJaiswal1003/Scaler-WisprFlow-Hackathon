import { expect, test } from "@playwright/test"
import { readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const here = path.dirname(fileURLToPath(import.meta.url))
const fixtures = JSON.parse(
  readFileSync(path.resolve(here, "../../../datasets/civic-fixtures/test-map-points.json"), "utf8"),
)
const point = fixtures.points.alpha as {
  latitude: number
  longitude: number
  location_source: string
  location_uncertainty_m: number
}
const evidencePng = Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex")

test("citizen disputes an officer response and prepares evidence-backed escalation", async ({ page }) => {
  test.setTimeout(180_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"

  async function demo(persona: "citizen" | "officer" | "admin") {
    const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona } })
    expect(response.status()).toBe(200)
    const session = await response.json() as { access_token: string; refresh_token: string }
    return { session, headers: { Authorization: `Bearer ${session.access_token}` } }
  }

  const citizen = await demo("citizen")
  const officer = await demo("officer")
  const admin = await demo("admin")
  const officerMe = await page.request.get(`${apiBase}/api/v1/users/me`, { headers: officer.headers })
  const officerId = ((await officerMe.json()) as { id: string }).id

  const draft = await page.request.post(`${apiBase}/api/v1/complaint-drafts`, {
    headers: citizen.headers,
    data: {
      category: "pothole",
      description: "Pothole and leaking water pipeline on the escalation test road",
      location: "Near the demonstration market in Bengaluru",
      latitude: point.latitude,
      longitude: point.longitude,
      location_source: point.location_source,
      location_uncertainty_m: point.location_uncertainty_m,
    },
  })
  expect(draft.status()).toBe(201)
  const draftBody = await draft.json() as { id: string; version: number }
  expect((await page.request.post(`${apiBase}/api/v1/complaint-drafts/${draftBody.id}/confirm?version=${draftBody.version}`, { headers: citizen.headers })).status()).toBe(200)
  const created = await page.request.post(`${apiBase}/api/v1/cases`, {
    headers: { ...citizen.headers, "Idempotency-Key": `escalation-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status()).toBe(201)
  const caseId = ((await created.json()) as { id: string }).id
  const caseResponse = await page.request.get(`${apiBase}/api/v1/cases/${caseId}`, { headers: citizen.headers })
  const tasks = ((await caseResponse.json()) as { tasks: { id: string; key: string; depends_on: string | null }[] }).tasks
  const water = tasks.find((task) => task.depends_on === null)
  const road = tasks.find((task) => task.depends_on !== null)
  expect(water?.id).toBeTruthy()
  expect(road?.id).toBeTruthy()

  for (const task of [water!, road!]) {
    const assigned = await page.request.post(`${apiBase}/api/v1/tasks/${task.id}/assign`, {
      headers: admin.headers,
      data: { officer_id: officerId },
    })
    expect(assigned.status()).toBe(200)
  }
  expect((await page.request.post(`${apiBase}/api/v1/tasks/${water!.id}/complete`, { headers: officer.headers, data: { note: "Leak inspection recorded complete" } })).status()).toBe(200)
  expect((await page.request.post(`${apiBase}/api/v1/tasks/${road!.id}/complete`, { headers: officer.headers, data: { note: "Road work recorded complete" } })).status()).toBe(200)
  const workEvidence = await page.request.post(`${apiBase}/api/v1/tasks/${road!.id}/evidence`, {
    headers: officer.headers,
    multipart: {
      description: "Road surface after intervention",
      file: { name: "work.png", mimeType: "image/png", buffer: evidencePng },
    },
  })
  expect(workEvidence.status()).toBe(201)
  const workEvidenceId = ((await workEvidence.json()) as { id: string }).id
  const response = await page.request.post(`${apiBase}/api/v1/cases/${caseId}/official-responses`, {
    headers: officer.headers,
    data: { text: "The assigned work was recorded complete with a work photograph.", evidence_ids: [workEvidenceId] },
  })
  expect(response.status()).toBe(200)

  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.refresh", token)
  }, citizen.session.refresh_token)
  await page.goto(`/app/complaints/${caseId}`)
  await expect(page.getByRole("heading", { name: /Pothole and leaking water pipeline/i, level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Work is reported done. Please check if it is fixed.")).toBeVisible()

  // The officer's response is shown in the "Is it fixed?" card; the detailed record stays collapsed.
  const fixedCard = page.getByRole("region", { name: "Is it fixed?" })
  await expect(fixedCard).toBeVisible()
  await expect(fixedCard.getByText("The assigned work was recorded complete with a work photograph.")).toBeVisible()
  const fullRecord = page.locator("details").filter({ has: page.locator("summary", { hasText: "Full record and history" }) })
  await expect(fullRecord).not.toHaveAttribute("open")
  await expect(page.getByRole("button", { name: "Prepare an escalation draft" })).toBeHidden()

  await expect(page.getByLabel("What should be recorded?")).toHaveCount(0)
  await fixedCard.getByRole("button", { name: "No, not fixed" }).click()
  await expect(fixedCard.getByRole("button", { name: "No, not fixed" })).toHaveAttribute("aria-pressed", "true")
  await fixedCard.getByLabel("What should be recorded?").fill("The pothole is still visible at the marked location.")
  await fixedCard.getByRole("button", { name: "I do not accept this response" }).click()

  // Disputing moves the complaint to higher review and opens the full record with the escalation tools.
  await expect(page.getByRole("region", { name: "Is it fixed?" })).toHaveCount(0, { timeout: 30_000 })
  await expect(page.getByText("Sent for a higher review").first()).toBeVisible()
  await expect(fullRecord).toHaveAttribute("open", "", { timeout: 30_000 })
  await expect(fullRecord.getByText("Disputed").first()).toBeVisible({ timeout: 30_000 })
  await expect(fullRecord.getByText("The pothole is still visible at the marked location.").first()).toBeVisible()
  await expect(fullRecord.getByText("Road surface after intervention").first()).toBeVisible()

  await page.getByRole("button", { name: "Prepare an escalation draft" }).click()
  await expect(page.getByLabel("Text of this draft")).toContainText("Pothole and leaking water pipeline", { timeout: 30_000 })
  await expect(page.getByText("Road surface after intervention").first()).toBeVisible()
  await expect(page.getByRole("button", { name: "Send this draft" })).toBeDisabled()
  await page.getByRole("button", { name: "Approve this version for download" }).click()
  await expect(page.getByRole("button", { name: "Download the approved record" })).toBeEnabled({ timeout: 30_000 })
  // Preparing an export is recorded, so the browser must ask with POST (BE-11).
  for (const [button, suffix, file] of [["Download the approved draft", "", /\.txt$/], ["Download the approved record", ".json", /\.json$/]] as const) {
    const exportRequest = page.waitForRequest((request) => request.url().endsWith(`/export${suffix}`))
    const download = page.waitForEvent("download")
    await page.getByRole("button", { name: button }).click()
    expect((await exportRequest).method()).toBe("POST")
    expect((await download).suggestedFilename()).toMatch(file)
  }
  await expect(page.getByRole("button", { name: "Send this draft" })).toBeEnabled()
  await page.getByRole("button", { name: "Send this draft" }).click()
  await expect(page.getByRole("alert").getByText(/No authorised destination is configured/i)).toBeVisible({ timeout: 30_000 })

  const feedback = await page.request.get(`${apiBase}/api/v1/cases/${caseId}/feedback`, { headers: citizen.headers })
  expect(feedback.status()).toBe(200)
  const decisions = await feedback.json() as { decision: string; comment: string }[]
  expect(decisions.at(-1)?.comment).toBe("The pothole is still visible at the marked location.")
})
