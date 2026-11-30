import { expect, test } from "@playwright/test"
import { readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const here = path.dirname(fileURLToPath(import.meta.url))
const fixtures = JSON.parse(
  readFileSync(path.resolve(here, "../../../datasets/civic-fixtures/test-map-points.json"), "utf8"),
) as { points: Record<string, { latitude: number; longitude: number; location_source: string; location_uncertainty_m: number }> }
const point = fixtures.points.alpha

test("citizen explicitly links a related report without merging complaints", async ({ page }) => {
  test.setTimeout(120_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const credentials = { email: `related-link-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`, password: "test-password" }

  expect((await page.request.post(`${apiBase}/api/v1/auth/register`, { data: credentials })).status()).toBe(201)
  const sessionResponse = await page.request.post(`${apiBase}/api/v1/auth/login`, { data: credentials })
  expect(sessionResponse.status()).toBe(200)
  const session = await sessionResponse.json() as { access_token: string; refresh_token: string }
  const headers = { Authorization: `Bearer ${session.access_token}` }

  async function createCase(description: string, key: string) {
    const draft = await page.request.post(`${apiBase}/api/v1/complaint-drafts`, {
      headers,
      data: {
        category: "pothole",
        description,
        location: "Shared test crossing",
        latitude: point.latitude,
        longitude: point.longitude,
        location_source: point.location_source,
        location_uncertainty_m: point.location_uncertainty_m,
        public_issue: true,
      },
    })
    expect(draft.status()).toBe(201)
    const draftBody = await draft.json() as { id: string; version: number }
    expect((await page.request.post(`${apiBase}/api/v1/complaint-drafts/${draftBody.id}/confirm?version=${draftBody.version}`, { headers })).status()).toBe(200)
    const submitted = await page.request.post(`${apiBase}/api/v1/cases`, {
      headers: { ...headers, "Idempotency-Key": key },
      data: { draft_id: draftBody.id },
    })
    expect(submitted.status()).toBe(201)
    return (await submitted.json()) as { id: string }
  }

  await createCase("First report for the same open pothole at the crossing", "related-link-first")
  const second = await createCase("Second citizen report for the same open pothole at the crossing", "related-link-second")

  await page.addInitScript((token) => {
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", "en")
  }, session.refresh_token)
  await page.goto(`/app/complaints/${second.id}`)

  await expect(page.getByRole("heading", { name: "Second citizen report for the same open pothole at the crossing", level: 1 })).toBeVisible({ timeout: 30_000 })
  // The detailed record (including nearby reports) sits behind a disclosure for an open case.
  const fullRecord = page.locator("details").filter({ has: page.locator("summary", { hasText: "Full record and history" }) })
  await expect(fullRecord).not.toHaveAttribute("open")
  await expect(page.getByRole("heading", { name: "Nearby reports" })).toBeHidden()
  await fullRecord.locator("summary").first().click()
  await expect(page.getByRole("heading", { name: "Nearby reports" })).toBeVisible({ timeout: 30_000 })
  await page.locator("summary").filter({ hasText: /^Nearby reports/ }).click()
  await expect(page.getByText("Nearby, same category").first()).toBeVisible()
  await page.getByLabel("Why are these the same issue?").first().fill("Both reports refer to the same pothole at the same marked crossing.")
  await page.getByRole("button", { name: "Record this as the same issue" }).first().click()
  await expect(page.getByText("Issue link recorded. The reports were not merged.")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Reports are not merged.").first()).toBeVisible()
  // Both complaints still exist as separate records on the server.
  const cases = await page.request.get(`${apiBase}/api/v1/cases`, { headers })
  expect(cases.status()).toBe(200)
  const descriptions = ((await cases.json()) as { description: string }[]).map((item) => item.description)
  expect(descriptions).toEqual(expect.arrayContaining([
    "First report for the same open pothole at the crossing",
    "Second citizen report for the same open pothole at the crossing",
  ]))
})
