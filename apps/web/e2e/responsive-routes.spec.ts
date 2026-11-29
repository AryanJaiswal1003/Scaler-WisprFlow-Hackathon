import { expect, test } from "@playwright/test"

const viewports = [
  { width: 360, height: 844 },
  { width: 390, height: 844 },
  { width: 1024, height: 768 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
]

async function expectNoHorizontalOverflow(page: import("@playwright/test").Page, label: string) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), { message: label }).toBeLessThanOrEqual(1)
}

test("core public and citizen routes do not horizontally overflow across required viewports", async ({ page }) => {
  test.setTimeout(240_000)
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  async function enterCitizen() {
    await page.goto("/")
    await page.getByRole("button", { name: "Enter as a citizen" }).click()
    await expect(page).toHaveURL(/\/app/, { timeout: 30_000 })
  }
  async function navigateCitizen(path: string) {
    if (path === "/app") return
    if (path === "/app/map") await page.getByRole("link", { name: "Map" }).click()
    else if (path === "/app/notifications") await page.getByRole("link", { name: /^Notifications/ }).click()
    else if (path === "/app/report") await page.getByRole("link", { name: "Report an issue" }).click()
    else {
      await page.locator("summary").filter({ hasText: /^Account/ }).click()
      const linkName = path === "/app/privacy" ? "Privacy" : path === "/app/data" ? "Your data" : "Memory"
      await page.getByRole("link", { name: linkName }).click()
    }
  }

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: /NagarSuno|What needs fixing/i }).first()).toBeVisible({ timeout: 30_000 })
    await expectNoHorizontalOverflow(page, `/ ${viewport.width}x${viewport.height}`)
  }

  const citizenRoutes = [
    { path: "/app", heading: "What needs fixing in your neighbourhood?" },
    { path: "/app/map", heading: "Bengaluru civic map" },
    { path: "/app/notifications", heading: "Notifications" },
    { path: "/app/report", heading: "What needs fixing in your neighbourhood?" },
    { path: "/app/privacy", heading: "Privacy" },
    { path: "/app/data", heading: "Your data" },
    { path: "/app/memory", heading: "Memory" },
  ]

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    for (const route of citizenRoutes) {
      await enterCitizen()
      await navigateCitizen(route.path)
      await expect(page.getByRole("heading", { name: route.heading, exact: true }).first()).toBeVisible({ timeout: 30_000 })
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
    await expect(page).toHaveURL(/\/officer/, { timeout: 30_000 })
  }
  async function navigateOfficer(path: string) {
    if (path === "/officer") return
    await page.getByRole("link", { name: /^Notifications/ }).click()
  }

  const officerRoutes = [
    { path: "/officer", heading: "Officer desk" },
    { path: "/officer/notifications", heading: "Notifications" },
  ]

  for (const viewport of viewports) {
    await page.setViewportSize(viewport)
    for (const route of officerRoutes) {
      await enterOfficer()
      await navigateOfficer(route.path)
      await expect(page.getByRole("heading", { name: route.heading, exact: true }).first()).toBeVisible({ timeout: 30_000 })
      await expectNoHorizontalOverflow(page, `${route.path} ${viewport.width}x${viewport.height}`)
    }
  }
})
