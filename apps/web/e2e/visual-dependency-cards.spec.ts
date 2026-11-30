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
  test.describe.serial(`dependency cards visual regression (${lang})`, () => {
    let refresh = ""
    let caseId = ""

    test.beforeAll(async ({ request }) => {
      const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
      const citizen = await demoCitizen(request, apiBase)
      refresh = citizen.session.refresh_token
      const created = await createCase(request, apiBase, citizen.headers)
      caseId = created.id
    })

    for (const viewport of viewports) {
      test(`layout stays readable at ${viewport.width}x${viewport.height}`, async ({ page }) => {
        test.setTimeout(180_000)
        await page.addInitScript(({ token, language }) => {
          localStorage.setItem("nagarsuno.interface", language)
          sessionStorage.setItem("nagarsuno.interface", language)
          localStorage.setItem("nagarsuno.voiceReplies", "off")
          sessionStorage.setItem("nagarsuno.refresh", token)
        }, { token: refresh, language: lang })

        await page.setViewportSize(viewport)
        await page.goto(`/app/complaints/${caseId}`)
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

        // Sticky header must not overlap the section heading when scrolled into view.
        const header = page.locator("header.glass").first()
        await heading.scrollIntoViewIfNeeded()
        const headerBox = await header.boundingBox()
        const headingBox = await heading.boundingBox()
        expect(headerBox).not.toBeNull()
        expect(headingBox).not.toBeNull()
        expect((headingBox as { y: number }).y).toBeGreaterThanOrEqual(((headerBox as { y: number; height: number }).y + (headerBox as { height: number }).height) - 1)

        // Status indicator must not compress the task description into a 1-character column.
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
            const badgeEl = (node as HTMLElement).querySelector("span.rounded-full") as HTMLElement | null
            if (!titleEl) return null
            const titleBox = titleEl.getBoundingClientRect()
            const badgeBox = badgeEl ? badgeEl.getBoundingClientRect() : null
            const titleStyle = getComputedStyle(titleEl)
            return {
              cardWidth: cardBox.width,
              titleWidth: titleBox.width,
              badgeWidth: badgeBox?.width ?? 0,
              wordBreak: titleStyle.wordBreak,
            }
          })
          expect(measurements).not.toBeNull()
          const m = measurements as { cardWidth: number; titleWidth: number; badgeWidth: number; wordBreak: string }
          expect(m.wordBreak).not.toBe("break-all")
          expect(m.titleWidth / Math.max(1, m.cardWidth)).toBeGreaterThan(0.45)
        }

        await expect(section).toHaveScreenshot(`dependency-cards-${lang}-${viewport.width}x${viewport.height}.png`, {
          animations: "disabled",
        })
      })
    }
  })
}

