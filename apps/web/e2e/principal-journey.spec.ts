import { expect, test, type Locator, type Page } from "@playwright/test"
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


/** Category tiles are visually-hidden radios inside big labels: tap the tile like a person would. */
async function chooseCategory(scope: Page | Locator, name: string) {
  // The radio's accessible name is the tile text: category label followed by a plain hint.
  const radio = scope.getByRole("radio", { name: new RegExp(`^${name}(\\s|$)`) })
  await expect(radio).toHaveCount(1)
  await radio.locator("xpath=ancestor::label[1]").click()
  return radio
}

test("citizen geotagged complaint survives review and lands on the map", async ({ page }) => {
  test.setTimeout(180_000)
  await page.addInitScript(() => sessionStorage.setItem("nagarsuno.interface", "en"))
  const description = "There is a pothole and a suspected leaking water pipeline."

  await page.goto("/")
  await expect(page.getByRole("heading", { name: "Tell us what is broken. We help get it fixed.", level: 1 })).toBeVisible()
  await page.getByRole("button", { name: "Enter as a citizen" }).click()
  await expect(page).toHaveURL(/\/app$/, { timeout: 30_000 })
  await expect(page.getByRole("heading", { name: "What needs fixing today?", level: 1 })).toBeVisible()

  // The first words typed on Home become the first message; the category is inferred from them.
  const homeBox = page.getByRole("textbox", { name: "What needs fixing in your neighbourhood?" })
  await homeBox.click()
  await homeBox.pressSequentially(description, { delay: 5 })
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })

  const chat = page.getByRole("region", { name: "Your report", exact: true })
  await expect(chat.getByText(description, { exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(chat.getByText("Understood, this is about: Water leak")).toBeVisible()
  await expect(chat.getByText("What kind of problem is it?")).toHaveCount(0)
  await expect(page.getByRole("radio", { name: "Pothole" })).toHaveCount(0)

  const question = page.locator("form").getByText(/^Thank you\. Where is it\? Name a road/)
  await expect(question).toBeVisible({ timeout: 30_000 })
  const box = page.getByRole("textbox", { name: "Your answer" })
  await box.click()
  await box.pressSequentially("Near the demonstration market in Bengaluru", { delay: 5 })
  await page.getByRole("button", { name: "Send answer" }).click()

  const review = page.getByRole("region", { name: "Check your report" })
  await expect(review).toBeVisible({ timeout: 30_000 })
  await expect(review.getByRole("textbox", { name: "What is wrong" })).toHaveValue(description)
  await expect(review.getByRole("textbox", { name: "Name of the place" })).toHaveValue("Near the demonstration market in Bengaluru")
  await expect(review.getByText("Water leak", { exact: true })).toBeVisible()

  // The citizen corrects the inferred category.
  await review.getByRole("button", { name: "Change", exact: true }).click()
  await chooseCategory(review, "Pothole")
  await expect(review.getByText("Pothole", { exact: true })).toBeVisible()
  await expect(review.getByText("You have changes that are not saved yet.")).toBeVisible()
  await review.getByRole("button", { name: "Save changes" }).click()
  await expect(review.getByText("You have changes that are not saved yet.")).toHaveCount(0, { timeout: 15_000 })
  await expect(review.getByRole("button", { name: "Save changes" })).toHaveCount(0)

  // No pin yet: sending is blocked until the place is on the map.
  await expect(review.getByText("Please add a pin on the map so the officer can find it.")).toBeVisible()
  await expect(review.getByRole("button", { name: "Send my complaint" })).toBeDisabled()
  const canvas = review.locator(".maplibregl-canvas")
  await expect(canvas).toBeVisible({ timeout: 30_000 })
  await canvas.click({ position: { x: 120, y: 90 } })
  await expect(review.getByText("Location added")).toBeVisible({ timeout: 15_000 })
  await expect(review.getByText("Please add a pin on the map so the officer can find it.")).toHaveCount(0)
  await expect(review.locator(".maplibregl-marker")).toHaveCount(1)
  await expect(review.getByRole("button", { name: "Send my complaint" })).toBeEnabled()

  // Refine the pin to exact fixture coordinates under "More options".
  await review.locator("summary").filter({ hasText: /^More options$/ }).click()
  await expect(review.getByLabel("Latitude")).not.toHaveValue("")
  await expect(review.getByLabel("How the point was chosen")).toHaveValue("user_selected")
  await review.getByLabel("Latitude").fill(String(point.latitude))
  await review.getByLabel("Longitude").fill(String(point.longitude))
  await expect(review.getByLabel("Latitude")).toHaveValue(String(point.latitude))
  await expect(review.getByLabel("Longitude")).toHaveValue(String(point.longitude))
  await expect(review.getByLabel("How the point was chosen")).toHaveValue("manual")
  await review.getByLabel("How the point was chosen").selectOption("user_selected")
  await expect(review.getByText("You have changes that are not saved yet.")).toBeVisible({ timeout: 15_000 })
  await review.getByRole("button", { name: "Save changes" }).click()
  await expect(review.getByText("You have changes that are not saved yet.")).toHaveCount(0, { timeout: 15_000 })

  await expect(review.locator("summary").filter({ hasText: /^Nearby reports/ })).toBeVisible()
  await expect(review.getByText("These are candidates for you to read. Reports are not merged.")).toHaveCount(0)
  await review.locator("summary").filter({ hasText: /^Nearby reports/ }).click()
  await expect(review.getByText("These are candidates for you to read. Reports are not merged.")).toBeVisible()
  await expect(review.locator("summary").filter({ hasText: /^Who may need to act/ })).toBeVisible()
  await expect(review.getByText("A person still has to review this suggestion.")).toHaveCount(0)
  await review.locator("summary").filter({ hasText: /^Who may need to act/ }).click()
  await expect(review.getByText("A person still has to review this suggestion.")).toBeVisible()

  // Photo: consent is required before the upload.
  await review.getByLabel("Upload photograph").setInputFiles({ name: "pothole.png", mimeType: "image/png", buffer: evidencePng })
  await expect(review.getByRole("button", { name: "pothole.png" })).toBeVisible()
  await review.getByRole("button", { name: "Add this photo" }).click()
  await expect(review.getByText("Please tick the box to keep your photo private first.")).toBeVisible()
  await review.getByLabel("Keep my photo private. Only people working on it can see it. Faces and number plates are not hidden automatically.").check()
  await review.getByRole("button", { name: "Add this photo" }).click()
  await expect(review.getByRole("button", { name: "Add this photo" })).toHaveCount(0, { timeout: 20_000 })
  await expect(review.getByAltText(description).first()).toBeVisible({ timeout: 20_000 })
  await expect(review.getByRole("button", { name: "Remove photo" })).toHaveCount(1)
  // The upload bumped the draft version; the refined pin must survive it.
  await expect(review.getByLabel("Latitude")).toHaveValue(String(point.latitude))
  await expect(review.getByLabel("Longitude")).toHaveValue(String(point.longitude))

  await review.getByRole("button", { name: "Send my complaint" }).click()
  await expect(review.getByText("Ready to send?")).toBeVisible()
  await review.getByRole("button", { name: "Yes, send my complaint" }).click()
  await page.waitForURL(/\/app\/complaints\/[^/]+$/, { timeout: 30_000 })

  await expect(page.getByRole("heading", { name: description, level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("list", { name: "Where is my complaint?" })).toBeVisible()
  await expect(page.getByText("Pothole", { exact: true }).first()).toBeVisible()
  await page.locator("summary").filter({ hasText: "Full record and history" }).click()
  await expect(page.getByText(`${point.latitude}, ${point.longitude}`).first()).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("This complaint has no map point.")).toHaveCount(0)
  await expect(page.getByAltText(description).first()).toBeVisible()

  await page.getByRole("link", { name: "Map", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Bengaluru civic map" })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText("Your exact report points")).toBeVisible()
  await expect.poll(() => page.locator('.maplibregl-marker[role="button"], .maplibregl-marker[tabindex="0"]').count()).toBe(0)
  await expect(page.getByRole("heading", { name: "Reports behind this map" })).toBeVisible()
  await page.getByText(/^Show records/).click()
  await expect(page.getByText(`${point.latitude}, ${point.longitude}`).first()).toBeVisible({ timeout: 20_000 })
})
