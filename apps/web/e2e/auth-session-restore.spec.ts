import { expect, test } from "@playwright/test"

test("citizen demo session survives reloads and direct protected route entry", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page).toHaveURL(/\/app$/, { timeout: 30_000 })
  await expect(page.getByRole("heading", { name: "What needs fixing today?", exact: true, level: 1 })).toBeVisible()

  await page.reload()
  await expect(page.getByRole("heading", { name: "What needs fixing today?", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page).toHaveURL(/\/app$/)

  await page.goto("/app/map")
  await expect(page.getByRole("heading", { name: "Bengaluru civic map", exact: true })).toBeVisible({ timeout: 30_000 })

  await page.goto("/app/notifications")
  await expect(page.getByRole("heading", { name: "Updates", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
})

test("officer demo session survives reloads and direct protected route entry", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as an officer" }).click()
  await expect(page).toHaveURL(/\/officer$/, { timeout: 30_000 })
  await expect(page.getByRole("heading", { name: "Officer desk", level: 1 })).toBeVisible()

  await page.reload()
  await expect(page.getByRole("heading", { name: "Officer desk", level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page).toHaveURL(/\/officer$/)

  await page.goto("/officer/notifications")
  await expect(page.getByRole("heading", { name: "Updates", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })
})
