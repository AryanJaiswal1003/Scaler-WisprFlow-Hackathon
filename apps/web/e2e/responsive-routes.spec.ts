import { expect, test, type Page } from "@playwright/test"

const viewports = [
  { width: 360, height: 844 },
  { width: 390, height: 844 },
  { width: 1024, height: 768 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
]

// Soft: report every overflowing route/viewport in one run instead of stopping at the first.
const softExpect = expect.configure({ soft: true })
async function expectNoHorizontalOverflow(page: Page, label: string) {
  await softExpect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), { message: `horizontal overflow on ${label}` }).toBeLessThanOrEqual(1)
}

test("core public and citizen routes do not horizontally overflow across required viewports", async ({ page }) => {
  test.setTimeout(300_000)
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  async function enterCitizen() {
    await page.goto("/")
    await page.getByRole("button", { name: "Enter as a citizen" }).click()
    await expect(page).toHaveURL(/\/app$/, { timeout: 30_000 })
    await expect(page.getByRole("heading", { name: "What needs fixing today?", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
  }
  async function navigateCitizen(path: string) {
    if (path === "/app") return
    // Below the md breakpoint these links live in the bottom tab bar, above it in the header.
    if (path === "/app/map") await page.getByRole("link", { name: "Map", exact: true }).click()
    else if (path === "/app/notifications") await page.getByRole("link", { name: /^Updates/ }).click()
    else if (path === "/app/report") await page.getByRole("link", { name: "Report", exact: true }).click()
    else {
      await page.locator("summary").filter({ hasText: /^Account$/ }).click()
      const linkName = path === "/app/privacy" ? "Privacy" : path === "/app/data" ? "Your data" : "Memory"
      await page.getByRole("link", { name: linkName, exact: true }).click()
    }
  }

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Tell us what is broken. We help get it fixed.", level: 1 })).toBeVisible({ timeout: 30_000 })
    await expect(page.getByRole("textbox", { name: "Report an issue" })).toBeVisible()
    await expectNoHorizontalOverflow(page, `/ ${viewport.width}x${viewport.height}`)
  }

  const citizenRoutes = [
    { path: "/app", url: /\/app$/, heading: "What needs fixing today?" },
    { path: "/app/map", url: /\/app\/map$/, heading: "Bengaluru civic map" },
    { path: "/app/notifications", url: /\/app\/notifications$/, heading: "Updates" },
    // /app/report starts a conversation and redirects to it.
    { path: "/app/report", url: /\/app\/report\/[^/]+$/, heading: "Your report" },
    { path: "/app/privacy", url: /\/app\/privacy$/, heading: "Privacy" },
    { path: "/app/data", url: /\/app\/data$/, heading: "Your data" },
    { path: "/app/memory", url: /\/app\/memory$/, heading: "Memory" },
  ]

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    for (const route of citizenRoutes) {
      await enterCitizen()
      await navigateCitizen(route.path)
      await expect(page).toHaveURL(route.url, { timeout: 30_000 })
      await expect(page.getByRole("heading", { name: route.heading, exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
      await expectNoHorizontalOverflow(page, `${route.path} ${viewport.width}x${viewport.height}`)
    }
  }
})

test("officer routes do not horizontally overflow across required viewports", async ({ page }) => {
  test.setTimeout(180_000)
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  async function enterOfficer() {
    await page.goto("/")
    await page.getByRole("button", { name: "Enter as an officer" }).click()
    await expect(page).toHaveURL(/\/officer$/, { timeout: 30_000 })
  }
  async function navigateOfficer(path: string) {
    if (path === "/officer") return
    await page.getByRole("link", { name: /^Updates/ }).click()
  }

  const officerRoutes = [
    { path: "/officer", url: /\/officer$/, heading: "Officer desk" },
    { path: "/officer/notifications", url: /\/officer\/notifications$/, heading: "Updates" },
  ]

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    for (const route of officerRoutes) {
      await enterOfficer()
      await navigateOfficer(route.path)
      await expect(page).toHaveURL(route.url, { timeout: 30_000 })
      await expect(page.getByRole("heading", { name: route.heading, exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
      await expectNoHorizontalOverflow(page, `${route.path} ${viewport.width}x${viewport.height}`)
    }
  }
})
