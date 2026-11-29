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

test("assigned officer acknowledges work, corrects department responsibility, and completes the task", async ({ page }) => {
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
      description: "Streetlight flickers outside the school gate",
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
    headers: { ...citizen.headers, "Idempotency-Key": `officer-responsibility-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status()).toBe(201)
  const caseId = ((await created.json()) as { id: string }).id
  const caseResponse = await page.request.get(`${apiBase}/api/v1/cases/${caseId}`, { headers: citizen.headers })
  const tasks = ((await caseResponse.json()) as { tasks: { id: string; status: string }[] }).tasks
  const readyTask = tasks.find((task) => task.status === "READY") ?? tasks[0]
  expect(readyTask?.id).toBeTruthy()

  for (const task of tasks) {
    const assigned = await page.request.post(`${apiBase}/api/v1/tasks/${task.id}/assign`, {
      headers: admin.headers,
      data: { officer_id: officerId },
    })
    expect(assigned.status()).toBe(200)
  }

  await page.addInitScript((token) => sessionStorage.setItem("nagarsuno.refresh", token), officer.session.refresh_token)
  await page.goto(`/officer/cases/${caseId}`)
  const officerNav = page.getByRole("navigation", { name: "NagarSuno" })
  await expect(officerNav.getByRole("link", { name: "Officer desk" })).toBeVisible({ timeout: 30_000 })
  await expect(officerNav.getByRole("link", { name: /^Notifications/ })).toBeVisible()
  await expect(page.getByRole("heading", { name: /Streetlight flickers outside the school gate/i })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Ready").first()).toBeVisible()
  const photoAccept = await page.locator('input[type="file"]').first().getAttribute("accept")
  expect(photoAccept).toContain("image/")
  expect(photoAccept).not.toContain("application/pdf")
  expect(photoAccept).not.toContain("video/")

  await page.getByRole("button", { name: "Acknowledge this task" }).click()
  await expect(page.getByText("Acknowledged").first()).toBeVisible({ timeout: 30_000 })

  const correctedAgency = "School Zone Lighting Response Cell"
  await page.getByLabel("Department label").fill(correctedAgency)
  await page.getByLabel("Why this label is changing").fill("The work is under the dedicated school-zone lighting response team.")
  await page.getByRole("button", { name: "Save the corrected label" }).click()
  await expect(page.getByText(correctedAgency).first()).toBeVisible({ timeout: 30_000 })

  await page.getByLabel("Work note").fill("Fixture checked and lamp replacement recorded at the marked school gate.")
  await page.getByRole("button", { name: "This task is complete" }).click()
  await expect(page.getByText("Completed").first()).toBeVisible({ timeout: 30_000 })
  await page.locator("summary").filter({ hasText: /^What has happened/ }).click()
  await expect(page.getByText("Task recorded complete").first()).toBeVisible()
})
