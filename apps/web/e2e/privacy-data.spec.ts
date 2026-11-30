import { expect, test, type Page } from "@playwright/test"

// Soft so that every page is still checked when one overflows; the test still fails.
// Known app bug (redesign): at 360px the citizen header (logo + language select + "Account")
// is ~374px wide, so every signed-in citizen page scrolls horizontally.
const softExpect = expect.configure({ soft: true })
async function expectNoHorizontalOverflow(page: Page, label: string) {
  await softExpect.poll(
    () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
    { message: `${label}: page must not scroll horizontally at 360px` },
  ).toBeLessThanOrEqual(0)
}

test("privacy, data, and memory pages stay readable on mobile", async ({ page }) => {
  test.setTimeout(120_000)
  await page.addInitScript(() => {
    sessionStorage.setItem("nagarsuno.interface", "en")
  })
  await page.setViewportSize({ width: 360, height: 844 })
  await page.goto("/")
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page.getByRole("heading", { name: "What needs fixing today?", level: 1 })).toBeVisible({ timeout: 30_000 })

  await page.goto("/app/privacy")
  await expect(page.getByRole("heading", { name: "Privacy", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Process microphone audio", { exact: true })).toHaveCount(0)
  await page.locator("summary").filter({ hasText: /^Consent choices/ }).click()
  await expect(page.getByText("Process microphone audio", { exact: true })).toBeVisible()
  await expectNoHorizontalOverflow(page, "/app/privacy")

  await page.goto("/app/data")
  await expect(page.getByRole("heading", { name: "Your data" })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Signed-in sessions")).toBeVisible()
  await expect(page.getByText("Semantic embeddings")).toBeVisible()
  await expectNoHorizontalOverflow(page, "/app/data")

  await page.goto("/app/memory")
  await expect(page.getByRole("heading", { name: "Memory", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("Optional memory is not the complaint file.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Save note" })).toBeDisabled()
  await expectNoHorizontalOverflow(page, "/app/memory")
})
