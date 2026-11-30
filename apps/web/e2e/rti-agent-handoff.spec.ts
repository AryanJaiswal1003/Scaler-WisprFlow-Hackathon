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

test("RTI agent fills a disputed case form and keeps portal handoff honest", async ({ page }) => {
  test.setTimeout(180_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const description = `Streetlight dark for weeks on RTI test lane ${Date.now()}`

  await page.addInitScript(() => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    window.open = ((url?: string | URL) => {
      window.sessionStorage.setItem("nagarsuno.test.openedPortal", String(url ?? ""))
      return null
    }) as typeof window.open
  })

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
      category: "streetlight",
      description,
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
    headers: { ...citizen.headers, "Idempotency-Key": `rti-browser-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status()).toBe(201)
  const caseId = ((await created.json()) as { id: string }).id
  const caseResponse = await page.request.get(`${apiBase}/api/v1/cases/${caseId}`, { headers: citizen.headers })
  const tasks = ((await caseResponse.json()) as { tasks: { id: string }[] }).tasks
  expect(tasks.length).toBeGreaterThan(0)

  for (const task of tasks) {
    const assigned = await page.request.post(`${apiBase}/api/v1/tasks/${task.id}/assign`, {
      headers: admin.headers,
      data: { officer_id: officerId },
    })
    expect(assigned.status()).toBe(200)
    expect((await page.request.post(`${apiBase}/api/v1/tasks/${task.id}/complete`, { headers: officer.headers, data: { note: "Streetlight repair recorded complete" } })).status()).toBe(200)
  }

  const workEvidence = await page.request.post(`${apiBase}/api/v1/tasks/${tasks[0].id}/evidence`, {
    headers: officer.headers,
    multipart: {
      description: "Streetlight work photo",
      file: { name: "light.png", mimeType: "image/png", buffer: evidencePng },
    },
  })
  expect(workEvidence.status()).toBe(201)
  const response = await page.request.post(`${apiBase}/api/v1/cases/${caseId}/official-responses`, {
    headers: officer.headers,
    data: { text: "The streetlight repair was recorded complete with work evidence.", evidence_ids: [((await workEvidence.json()) as { id: string }).id] },
  })
  expect(response.status()).toBe(200)
  const version = ((await response.json()) as { assessment: { version: number } }).assessment.version
  const disputed = await page.request.post(`${apiBase}/api/v1/cases/${caseId}/dispute`, {
    headers: citizen.headers,
    data: { comment: "The lane is still dark at night.", assessment_version: version },
  })
  expect(disputed.status()).toBe(200)

  await page.goto("/")
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page.getByRole("heading", { name: "What needs fixing today?", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
  const mine = page.getByRole("region", { name: "My complaints" })
  // A disputed complaint has been sent for a higher review, so it is listed under "In progress".
  await mine.getByRole("tab", { name: /^In progress/ }).click()
  const card = mine.getByRole("listitem").filter({ has: page.getByRole("link", { name: description, exact: true }) })
  await expect(card).toHaveCount(1, { timeout: 30_000 })
  await expect(card.getByText("Sent for a higher review")).toBeVisible()
  await card.getByRole("link", { name: description, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/app/complaints/${caseId}$`))
  await expect(page.getByRole("heading", { name: description, exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
  // DISPUTED opens the full record automatically so the RTI panel is reachable.
  const fullRecord = page.locator("details").filter({ has: page.locator("summary", { hasText: "Full record and history" }) })
  await expect(fullRecord).toHaveAttribute("open", "")
  await expect(page.getByRole("heading", { name: "Ask for information (RTI)" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("The live RTI assistant is unavailable, so NagarSuno will fill the form from stored case records.")).toBeVisible()
  await expect(page.getByText(/Runtime/)).toHaveCount(0)
  await expect(page.getByText("Submission stays on the government website.")).toBeVisible()

  const application = page.getByLabel("Full application text")
  await expect(application).toContainText("Right to Information Act", { timeout: 60_000 })
  await expect(application).toContainText(caseId)
  await expect(page.getByRole("textbox", { name: "Subject", exact: true })).toHaveValue(/streetlight/i)
  await expect(page.getByRole("textbox", { name: "Public authority / department", exact: true })).not.toHaveValue("")

  await page.getByLabel("I understand this does not file my RTI inside NagarSuno, and no government receipt is created here.").check()
  await expect(page.getByRole("button", { name: "Open the government RTI website" })).toBeEnabled()
  await page.getByRole("button", { name: "Open the government RTI website" }).click()

  await expect(page.getByText(/website was opened for you/i)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Your RTI is not filed until you complete it on that website.")).toBeVisible()
  await expect(page.getByText("NagarSuno has no government registration number for this request.")).toBeVisible()
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("nagarsuno.test.openedPortal") ?? "")).toMatch(/^https:\/\//)
})
