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
  { width: 360, height: 844 },
  { width: 1024, height: 768 },
  { width: 1440, height: 900 },
]

const languages = ["en", "hi", "kn"] as const
const zoomLevels = [0.9, 1, 1.1] as const

async function demoCitizen(request: import("@playwright/test").APIRequestContext, apiBase: string) {
  const response = await request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { access_token: string; refresh_token: string }
  return { session, headers: { Authorization: `Bearer ${session.access_token}` } }
}

async function createCase(request: import("@playwright/test").APIRequestContext, apiBase: string, headers: Record<string, string>) {
  const draft = await request.post(`${apiBase}/api/v1/complaint-drafts`, {
    headers,
    data: {
      category: "road_damage",
      description: [
        "Road surface is broken and unsafe near the bus stop and the school gate.",
        "Please inspect whether water supply, sewage, or wastewater infrastructure work is needed before permanent restoration.",
        "The issue worsens during rain and is affecting traffic safety.",
      ].join(" "),
      location: "Near the demonstration market in Bengaluru",
      latitude: point.latitude,
      longitude: point.longitude,
      location_source: point.location_source,
      location_uncertainty_m: point.location_uncertainty_m,
    },
  })
  expect(draft.status()).toBe(201)
  const draftBody = await draft.json() as { id: string; version: number }
  expect((await request.post(`${apiBase}/api/v1/complaint-drafts/${draftBody.id}/confirm?version=${draftBody.version}`, { headers })).status()).toBe(200)
  const created = await request.post(`${apiBase}/api/v1/cases`, {
    headers: { ...headers, "Idempotency-Key": `visual-deps-${Date.now()}` },
    data: { draft_id: draftBody.id },
  })
  expect(created.status()).toBe(201)
  return (await created.json()) as { id: string }
}

for (const lang of languages) {
  for (const viewport of viewports) {
    test(`dependency cards visual regression (${lang}) ${viewport.width}x${viewport.height}`, async ({ page, request }) => {
      test.setTimeout(180_000)
      const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
      const citizen = await demoCitizen(request, apiBase)
      const created = await createCase(request, apiBase, citizen.headers)

      await page.addInitScript(({ token, language }) => {
        localStorage.setItem("nagarsuno.interface", language)
        sessionStorage.setItem("nagarsuno.interface", language)
        localStorage.setItem("nagarsuno.voiceReplies", "off")
        if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", token)
      }, { token: citizen.session.refresh_token, language: lang })

      await page.setViewportSize(viewport)
      await page.goto(`/app/complaints/${created.id}`)
      await expect(page.getByRole("link", { name: "NagarSuno" })).toBeVisible({ timeout: 30_000 })

      const fullRecord = page.getByTestId("case-full-record-summary")
      await expect(fullRecord).toBeVisible({ timeout: 30_000 })
      await fullRecord.scrollIntoViewIfNeeded()
      await fullRecord.click()

      const detailsSummary = page.getByTestId("case-dependencies-summary")
      await expect(detailsSummary).toBeVisible({ timeout: 30_000 })
      await detailsSummary.scrollIntoViewIfNeeded()
      await detailsSummary.click()

      const section = page.getByTestId("dependency-view")
      const heading = page.getByTestId("dependency-view-heading")
      await expect(section).toBeVisible({ timeout: 30_000 })
      await expect(heading).toBeVisible({ timeout: 30_000 })

      const header = page.locator("header.glass").first()
      await heading.scrollIntoViewIfNeeded()
      const headerBox = await header.boundingBox()
      const headingBox = await heading.boundingBox()
      expect(headerBox).not.toBeNull()
      expect(headingBox).not.toBeNull()
      expect((headingBox as { y: number }).y).toBeGreaterThanOrEqual(((headerBox as { y: number; height: number }).y + (headerBox as { height: number }).height) - 1)

      for (const zoom of zoomLevels) {
        await page.evaluate((value) => { (document.documentElement as HTMLElement).style.zoom = String(value) }, zoom)

        const cards = section.locator("ol > li")
        const cardCount = await cards.count()
        expect(cardCount).toBeGreaterThan(0)
        for (let i = 0; i < cardCount; i += 1) {
          const card = cards.nth(i)
          const title = card.locator("p.font-serif").first()
          await expect(title).toBeVisible()
          const measurements = await card.evaluate((node) => {
            const cardBox = (node as HTMLElement).getBoundingClientRect()
            const titleEl = (node as HTMLElement).querySelector("p.font-serif") as HTMLElement | null
            const titleStyle = titleEl ? getComputedStyle(titleEl) : null
            if (!titleEl || !titleStyle) return null
            const titleBox = titleEl.getBoundingClientRect()
            return {
              cardWidth: cardBox.width,
              titleWidth: titleBox.width,
              wordBreak: titleStyle.wordBreak,
            }
          })
          expect(measurements).not.toBeNull()
          const m = measurements as { cardWidth: number; titleWidth: number; wordBreak: string }
          expect(m.wordBreak).not.toBe("break-all")
          // The title must keep a usable width; status badges must not squeeze it.
          expect(m.titleWidth / Math.max(1, m.cardWidth)).toBeGreaterThan(0.55)
        }

        // Only snapshot at the default zoom to keep the suite fast and stable.
        if (zoom === 1) {
          await expect(section).toHaveScreenshot(`dependency-cards-${lang}-${viewport.width}x${viewport.height}.png`, { animations: "disabled" })
        }
      }
    })
  }
}

