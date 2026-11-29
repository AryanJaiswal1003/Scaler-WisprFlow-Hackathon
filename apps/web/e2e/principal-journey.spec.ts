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
const evidencePng = Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex")

test("citizen geotagged complaint survives review and lands on the map", async ({ page }) => {
  test.setTimeout(180_000)
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))

  await page.goto("/")
  await expect(page.getByRole("heading", { name: /NagarSuno/i })).toBeVisible()
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page).toHaveURL(/\/app/, { timeout: 30_000 })

  await page.goto("/app/report")
  await expect(page.getByRole("button", { name: "Type the report" })).toBeEnabled({ timeout: 30_000 })
  await page.getByRole("button", { name: "Type the report" }).click()
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })

  await page.getByRole("radio", { name: "Pothole" }).check()
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/Please describe the issue/i)).toBeVisible({ timeout: 20_000 })

  async function answer(prompt: RegExp, text: string) {
    await expect(page.locator("form").getByText(prompt)).toBeVisible({ timeout: 20_000 })
    const box = page.getByLabel("Your answer")
    await expect(box).toBeVisible()
    await box.click()
    await box.fill("")
    await box.pressSequentially(text, { delay: 10 })
    await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled({ timeout: 10_000 })
    await page.getByRole("button", { name: "Send answer" }).click()
  }

  await answer(/Please describe the issue/i, "There is a pothole and a suspected leaking water pipeline.")
  await answer(/Where is the issue/i, "Near the demonstration market in Bengaluru")

  await expect(page.getByRole("heading", { name: "Complaint draft" })).toBeVisible({ timeout: 30_000 })
  await expect(page.locator("summary").filter({ hasText: /^Nearby reports/ })).toBeVisible()
  await expect(page.getByText("These are candidates for you to read. Reports are not merged.")).toHaveCount(0)
  await page.locator("summary").filter({ hasText: /^Nearby reports/ }).click()
  await expect(page.getByText("These are candidates for you to read. Reports are not merged.")).toBeVisible()
  await expect(page.locator("summary").filter({ hasText: /^Who may need to act/ })).toBeVisible()
  await expect(page.getByText("A person still has to review this suggestion.")).toHaveCount(0)
  await page.locator("summary").filter({ hasText: /^Who may need to act/ }).click()
  await expect(page.getByText("A person still has to review this suggestion.")).toBeVisible()

  await page.getByLabel("I agree to store this evidence file privately. People and number plates are not removed automatically.").check()
  await page.getByLabel("Upload photograph").setInputFiles({ name: "pothole.png", mimeType: "image/png", buffer: evidencePng })
  await page.getByText("Upload evidence", { exact: true }).click()
  await expect(page.getByText("No evidence files yet.")).toHaveCount(0, { timeout: 20_000 })
  await expect(page.getByAltText("There is a pothole and a suspected leaking water pipeline.")).toBeVisible({ timeout: 20_000 })

  await page.getByLabel("Latitude").fill(String(point.latitude))
  await page.getByLabel("Longitude").fill(String(point.longitude))
  await page.getByLabel("How the point was chosen").selectOption("user_selected")

  await page.getByRole("button", { name: "Save changes" }).click()
  await expect(page.getByText("This draft has no map point.")).toHaveCount(0, { timeout: 15_000 })

  await page.getByRole("button", { name: "Approval step" }).click()
  await expect(page.getByRole("button", { name: "Approve this version" })).toBeEnabled({ timeout: 20_000 })
  await page.getByRole("button", { name: "Approve this version" }).click()
  await expect(page.getByRole("button", { name: "Submit the complaint" })).toBeEnabled({ timeout: 20_000 })
  await page.getByRole("button", { name: "Submit the complaint" }).click()
  await page.waitForURL(/\/app\/complaints\//, { timeout: 30_000 })

  await expect(page.getByText(`${point.latitude}, ${point.longitude}`).first()).toBeVisible()
  await expect(page.getByText("This complaint has no map point.")).toHaveCount(0)
  await expect(page.getByAltText("There is a pothole and a suspected leaking water pipeline.")).toBeVisible()

  await page.goto("/app/map")
  await expect(page.getByRole("heading", { name: "Bengaluru civic map" })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText("Your exact report points")).toBeVisible()
  await expect.poll(() => page.locator('.maplibregl-marker[role="button"], .maplibregl-marker[tabindex="0"]').count()).toBe(0)
  await expect(page.getByRole("heading", { name: "Reports behind this map" })).toBeVisible()
  await page.getByText(/^Show records/).click()
  await expect(page.getByText(`${point.latitude}, ${point.longitude}`).first()).toBeVisible({ timeout: 20_000 })
})
