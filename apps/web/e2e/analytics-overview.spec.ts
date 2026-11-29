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

test("citizen and officer homes show role-scoped stored analytics", async ({ page }) => {
  test.setTimeout(180_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"

  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))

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
      description: "Streetlight analytics case near the school gate",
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
    headers: { ...citizen.headers, "Idempotency-Key": `analytics-browser-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status()).toBe(201)
  const caseId = ((await created.json()) as { id: string }).id
  const caseResponse = await page.request.get(`${apiBase}/api/v1/cases/${caseId}`, { headers: citizen.headers })
  const tasks = ((await caseResponse.json()) as { tasks: { id: string }[] }).tasks
  expect(tasks.length).toBeGreaterThan(0)
  expect((await page.request.post(`${apiBase}/api/v1/tasks/${tasks[0].id}/assign`, {
    headers: admin.headers,
    data: { officer_id: officerId },
  })).status()).toBe(200)

  await page.addInitScript((token) => sessionStorage.setItem("nagarsuno.refresh", token), citizen.session.refresh_token)
  await page.goto("/app")
  await expect(page.getByRole("heading", { name: "Civic overview" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("owned cases", { exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Scope snapshot" })).toBeVisible()
  await expect(page.getByText("No time or scope filter is exposed by this API.")).toBeVisible()
  await expect(page.getByRole("slider", { name: "Scope" })).toHaveCount(0)
  await expect(page.getByText("Streetlight").first()).toBeVisible()
  await expect(page.getByText("No neglect score is produced.")).toBeVisible()

  const officerPage = await page.context().newPage()
  await officerPage.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.refresh", token)
  }, officer.session.refresh_token)
  await officerPage.goto("/officer")
  await expect(officerPage.getByRole("heading", { name: "Officer desk", level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(officerPage.getByRole("heading", { name: "Department tasks" })).toBeVisible()
  await expect(officerPage.getByRole("heading", { name: "Civic overview" })).toBeVisible({ timeout: 30_000 })
  await expect(officerPage.getByText("assigned cases", { exact: true })).toBeVisible()
  await expect(officerPage.getByRole("heading", { name: "Scope snapshot" })).toBeVisible()
  await expect(officerPage.getByRole("slider", { name: "Scope" })).toHaveCount(0)
  await expect(officerPage.locator("summary").filter({ hasText: /^More active tasks/ })).toBeVisible()
  await expect(officerPage.getByText("No neglect score is produced.")).toBeVisible()
  await expect.poll(() => officerPage.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
})
