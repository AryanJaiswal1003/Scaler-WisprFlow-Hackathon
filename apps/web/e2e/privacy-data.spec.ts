import { expect, test } from "@playwright/test"

test("privacy, data, and memory pages stay readable on mobile", async ({ page }) => {
  test.setTimeout(120_000)
  await page.addInitScript(() => {
    sessionStorage.setItem("nagarsuno.interface", "en")
  })
  await page.setViewportSize({ width: 360, height: 844 })
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page).toHaveURL(/\/app/, { timeout: 30_000 })

  await page.goto("/app/privacy")
  await expect(page.getByRole("heading", { name: "Privacy", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Process microphone audio")).toHaveCount(0)
  await page.locator("summary").filter({ hasText: /^Consent choices/ }).click()
  await expect(page.getByText("Process microphone audio")).toBeVisible()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)

  await page.goto("/app/data")
  await expect(page.getByRole("heading", { name: "Your data" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Signed-in sessions")).toBeVisible()
  await expect(page.getByText("Semantic embeddings")).toBeVisible()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)

  await page.goto("/app/memory")
  await expect(page.getByRole("heading", { name: "Memory", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Optional memory is not the complaint file.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Save note" })).toBeDisabled()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
})
