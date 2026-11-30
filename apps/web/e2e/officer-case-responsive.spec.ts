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

const viewports = [
  { width: 375, height: 844 },
  { width: 768, height: 900 },
  { width: 1024, height: 768 },
  { width: 1366, height: 900 },
] as const

const zoomLevels = [0.9, 1, 1.1] as const

test("officer case page keeps dependency + responsibility cards readable across zoom", async ({ page, request }) => {
  test.setTimeout(240_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const demoGroupId = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

  async function demo(persona: "citizen" | "officer") {
    const response = await request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona, group_id: demoGroupId } })
    expect(response.status(), await response.text()).toBe(200)
    const session = await response.json() as { access_token: string; refresh_token: string }
    return { session, headers: { Authorization: `Bearer ${session.access_token}` } }
  }

  const citizen = await demo("citizen")
  await demo("officer")

  const draft = await request.post(`${apiBase}/api/v1/complaint-drafts`, {
    headers: citizen.headers,
    data: {
      category: "road_damage",
      description: [
        "Road surface is broken and unsafe near the bus stop and the school gate.",
        "Please inspect whether water supply, sewage, or wastewater infrastructure work is needed before permanent restoration.",
        "The issue worsens during rain and is affecting traffic safety. Provide an update after inspection.",
      ].join(" "),
      location: "Near the demonstration market in Bengaluru",
      latitude: point.latitude,
      longitude: point.longitude,
      location_source: point.location_source,
      location_uncertainty_m: point.location_uncertainty_m,
    },
  })
  expect(draft.status(), await draft.text()).toBe(201)
  const draftBody = await draft.json() as { id: string; version: number }
  expect((await request.post(`${apiBase}/api/v1/complaint-drafts/${draftBody.id}/confirm?version=${draftBody.version}`, { headers: citizen.headers })).status()).toBe(200)

  const created = await request.post(`${apiBase}/api/v1/cases`, {
    headers: { ...citizen.headers, "Idempotency-Key": `officer-case-responsive-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status(), await created.text()).toBe(201)
  const caseId = ((await created.json()) as { id: string }).id

  // Make the UI use the same demo group as the created case.
  await page.addInitScript(({ groupId }) => {
    localStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.interface", "en")
    localStorage.setItem("nagarsuno.voiceReplies", "off")
    localStorage.setItem("nagarsuno.demo_group_id", groupId)
  }, { groupId: demoGroupId })

  // Log in through the public entrypoint (uses demo_group_id) to ensure the officer session is set up consistently.
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as an officer" }).click()
  await expect(page.getByRole("heading", { level: 1, name: "Officer desk" })).toBeVisible({ timeout: 30_000 })

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    await page.goto(`/officer/cases/${caseId}`)

    await expect(page.getByRole("heading", { level: 1, name: /Road surface is broken/i })).toBeVisible({ timeout: 30_000 })

    const routingSummary = page.locator("summary").filter({ hasText: /^Who may need to act$/ }).first()
    const dependenciesSummary = page.getByTestId("case-dependencies-summary")
    await expect(dependenciesSummary).toBeVisible()
    await dependenciesSummary.scrollIntoViewIfNeeded()

    await dependenciesSummary.click()
    const dependencySection = page.getByTestId("dependency-view")
    await expect(dependencySection).toBeVisible({ timeout: 30_000 })

    // Routing is optional; open it when present.
    if (await routingSummary.count()) {
      await routingSummary.scrollIntoViewIfNeeded()
      await routingSummary.click()
      await expect(page.getByRole("heading", { name: /^Who may need to act$/ })).toBeVisible({ timeout: 30_000 })
    }

    for (const zoom of zoomLevels) {
      await page.evaluate((value) => { (document.documentElement as HTMLElement).style.zoom = String(value) }, zoom)

      // Dependency cards: title should not be squeezed into a narrow column.
      const cards = dependencySection.locator("ol > li")
      const count = await cards.count()
      expect(count).toBeGreaterThan(0)
      for (let i = 0; i < count; i += 1) {
        const measurements = await cards.nth(i).evaluate((node) => {
          const cardBox = (node as HTMLElement).getBoundingClientRect()
          const titleEl = (node as HTMLElement).querySelector("p.font-serif") as HTMLElement | null
          if (!titleEl) return null
          const titleBox = titleEl.getBoundingClientRect()
          const style = getComputedStyle(titleEl)
          return { cardWidth: cardBox.width, titleWidth: titleBox.width, wordBreak: style.wordBreak }
        })
        expect(measurements).not.toBeNull()
        const m = measurements as { cardWidth: number; titleWidth: number; wordBreak: string }
        expect(m.wordBreak).not.toBe("break-all")
        expect(m.titleWidth / Math.max(1, m.cardWidth)).toBeGreaterThan(0.55)
      }

      // Responsibility cards (when present): cards should share horizontal space (not collapse into thin columns).
      const candidateList = page.locator("ul").filter({ hasText: /Official channels|Sources|Still uncertain|Uncertainty/i }).first()
      if (await candidateList.count()) {
        const listBox = await candidateList.boundingBox()
        if (listBox) {
          const firstCard = candidateList.locator("li").first()
          const cardBox = await firstCard.boundingBox()
          if (cardBox) expect(cardBox.width / Math.max(1, listBox.width)).toBeGreaterThan(0.35)
        }
      }

      if (viewport.width === 1366 && zoom === 0.9) {
        await expect(dependencySection).toHaveScreenshot(`officer-dependency-cards-${viewport.width}x${viewport.height}-zoom${Math.round(zoom * 100)}.png`, { animations: "disabled" })
      }
    }
  }
})

