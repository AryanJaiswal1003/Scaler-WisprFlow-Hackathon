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

test("citizen home lists own complaints without analytics while the officer desk shows role-scoped stored analytics", async ({ page }) => {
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
  const marker = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const description = `Streetlight analytics case near the school gate ${marker}`

  async function createAssignedCase(text: string, key: string) {
    const draft = await page.request.post(`${apiBase}/api/v1/complaint-drafts`, {
      headers: citizen.headers,
      data: {
        category: "streetlight",
        description: text,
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
      headers: { ...citizen.headers, "Idempotency-Key": key },
      data: { draft_id: draftBody.id },
    })
    expect(created.status()).toBe(201)
    const caseId = ((await created.json()) as { id: string }).id
    const caseResponse = await page.request.get(`${apiBase}/api/v1/cases/${caseId}`, { headers: citizen.headers })
    const tasks = ((await caseResponse.json()) as { tasks: { id: string }[] }).tasks
    expect(tasks.length).toBeGreaterThan(0)
    for (const task of tasks) {
      expect((await page.request.post(`${apiBase}/api/v1/tasks/${task.id}/assign`, {
        headers: admin.headers,
        data: { officer_id: officerId },
      })).status()).toBe(200)
    }
    return caseId
  }

  // Give the officer more active tasks than the desk previews (9), so the overflow disclosure
  // is exercised regardless of what other runs left in the shared dev database.
  for (let index = 1; index <= 10; index += 1) {
    await createAssignedCase(`Streetlight analytics backlog ${index} ${marker}`, `analytics-backlog-${marker}-${index}`)
  }
  // Created last so it is the newest complaint and sits on the first page of the citizen's list.
  await createAssignedCase(description, `analytics-browser-${marker}`)

  await page.addInitScript((token) => sessionStorage.setItem("nagarsuno.refresh", token), citizen.session.refresh_token)
  await page.goto("/app")
  await expect(page.getByRole("heading", { name: "What needs fixing today?", level: 1 })).toBeVisible({ timeout: 30_000 })
  // The citizen home is a plain list of the citizen's own complaints; analytics moved to the officer desk.
  const mine = page.getByRole("region", { name: "My complaints" })
  const card = mine.getByRole("listitem").filter({ has: page.getByRole("link", { name: description, exact: true }) })
  await expect(card).toHaveCount(1, { timeout: 30_000 })
  await expect(card.getByText("Streetlight", { exact: true })).toBeVisible()
  await expect(card.getByRole("list", { name: "Where is my complaint?" })).toBeVisible()
  await mine.getByRole("tab", { name: /^In progress/ }).click()
  await expect(card).toHaveCount(1)
  await mine.getByRole("tab", { name: /^Done/ }).click()
  await expect(card).toHaveCount(0)
  await expect(page.getByRole("heading", { name: "Civic overview" })).toHaveCount(0)
  await expect(page.getByRole("heading", { name: "Scope snapshot" })).toHaveCount(0)
  await expect(page.getByText("owned cases", { exact: true })).toHaveCount(0)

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
