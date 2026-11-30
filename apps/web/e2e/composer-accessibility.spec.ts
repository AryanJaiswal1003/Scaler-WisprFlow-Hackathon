import { expect, test, type Locator, type Page } from "@playwright/test"

const evidencePng = Buffer.from("89504e470d0a1a0a0000000d494844520000001400000014080200000002eb8a5a0000002a49444154789c63fccf403e60a2402fc3a866120113a91a90c1a866120113a91a90c1a866120145010600229c012723ed7cb40000000049454e44ae426082", "hex")
const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"

async function noHorizontalOverflow(page: Page) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
}

async function signInAsDemoCitizen(page: Page, language = "en") {
  const response = await page.request.post(`${apiBase}/api/v1/auth/demo`, { data: { persona: "citizen" } })
  expect(response.status()).toBe(200)
  const session = await response.json() as { refresh_token: string }
  await page.addInitScript(([token, lang]) => {
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", token)
    sessionStorage.setItem("nagarsuno.interface", lang)
    localStorage.setItem("nagarsuno.interface", lang)
  }, [session.refresh_token, language] as const)
}

/** Answers the current free-text question through the shared composer. */
async function answer(page: Page, prompt: RegExp, text: string) {
  await expect(page.locator("form").getByText(prompt)).toBeVisible({ timeout: 30_000 })
  const box = page.getByRole("textbox", { name: "Your answer" })
  await box.fill(text)
  await expect(box).toHaveValue(text)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await page.getByRole("button", { name: "Send answer" }).click()
}


/** Category tiles are visually-hidden radios inside big labels: tap the tile like a person would. */
async function chooseCategory(scope: Page | Locator, name: string) {
  // The radio's accessible name is the tile text: category label followed by a plain hint.
  const radio = scope.getByRole("radio", { name: new RegExp(`^${name}(\\s|$)`) })
  await expect(radio).toHaveCount(1)
  await radio.locator("xpath=ancestor::label[1]").click()
  return radio
}

test("public landing composer uses chatbox controls and sends typed text straight into the report", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })

  await page.goto("/")
  await page.getByLabel("Interface language", { exact: true }).click()
  await page.getByRole("radio", { name: /^हिन्दी/ }).click()
  await expect(page.locator("html")).toHaveAttribute("lang", "hi")
  await expect(page.getByRole("button", { name: "नागरिक के रूप में प्रवेश" })).toBeVisible()
  await expect(page.getByRole("textbox", { name: "समस्या दर्ज करें" })).toBeVisible()
  await expect.poll(() => page.evaluate(() => localStorage.getItem("nagarsuno.interface"))).toBe("hi")
  await page.getByLabel("इंटरफ़ेस भाषा", { exact: true }).click()
  await page.getByRole("radio", { name: /^English/ }).click()
  await expect(page.locator("html")).toHaveAttribute("lang", "en")

  const landingComposer = page.getByRole("textbox", { name: "Report an issue" })
  await expect(landingComposer).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("This is a demo. Nothing is sent to a government office yet.")).toBeVisible()
  await expect(page.getByText(/local prototype/i)).toHaveCount(0)
  await expect(page.getByText(/No speech provider configured/i)).toHaveCount(0)
  // Labelled (never icon-only) voice, photo and send controls.
  await expect(page.getByRole("button", { name: "Speak" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Photo" })).toBeVisible()
  const send = page.getByRole("button", { name: "Send answer" })
  await expect(send).toBeVisible()
  await expect(send).toHaveText("Send")
  await expect(send).toBeDisabled()
  await noHorizontalOverflow(page)

  await page.getByRole("button", { name: "Street light not working for a week" }).click()
  await expect(landingComposer).toHaveValue("Street light not working for a week")
  await expect(send).toBeEnabled()

  const typedReport = "Broken streetlight beside the park entrance."
  await landingComposer.fill(typedReport)
  await send.click()
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })

  // Signed in as the demo citizen, and the typed text was sent as the first message.
  const chat = page.getByRole("region", { name: "Your report", exact: true })
  await expect(chat.getByText(typedReport, { exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(chat.getByText("Understood, this is about: Streetlight")).toBeVisible()
  await expect(page.locator("form").getByText(/^You said it is beside the park entrance\. Is that the place\?/)).toBeVisible()
  await expect(page.getByRole("textbox", { name: "Your answer" })).toHaveValue("")
  const citizenNav = page.getByRole("navigation", { name: "NagarSuno" })
  await expect(citizenNav.getByRole("link", { name: "Report", exact: true })).toBeVisible()
  await expect(citizenNav.getByRole("link", { name: "Map", exact: true })).toBeVisible()
  await expect(citizenNav.getByRole("link", { name: /^Updates/ })).toBeVisible()
})

test("home composer shows mic beside send and carries typed text into the report flow", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await signInAsDemoCitizen(page)

  await page.goto("/app")
  const citizenNav = page.getByRole("navigation", { name: "NagarSuno" })
  await expect(citizenNav.getByRole("link", { name: "Report", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(citizenNav.getByRole("link", { name: /^Updates/ })).toBeVisible()
  const homeComposer = page.getByRole("textbox", { name: "What needs fixing in your neighbourhood?" })
  await expect(homeComposer).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("button", { name: "Speak" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Photo" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Send answer" })).toBeDisabled()
  await noHorizontalOverflow(page)

  // Text without a recognisable category keyword: the category is asked, but the words are kept.
  const typedReport = "The road surface is broken beside the bus stop."
  await homeComposer.fill(typedReport)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await expect(page.getByRole("button", { name: "Speak" })).toBeVisible()
  await page.getByRole("button", { name: "Send answer" }).click()
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })

  const chat = page.getByRole("region", { name: "Your report", exact: true })
  await expect(chat.getByText(typedReport, { exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("group", { name: "What kind of problem is it?" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Send answer" })).toBeDisabled()
  await expect(await chooseCategory(page, "Road damage")).toBeChecked()
  await page.getByRole("button", { name: "Send answer" }).click()
  // The description from Home was kept, so the next question is the place; it was heard in the sentence, and another place can still be typed.
  await answer(page, /^You said it is beside the bus stop\. Is that the place\?/, "Near the demonstration market in Bengaluru")
  const review = page.getByRole("region", { name: "Check your report" })
  await expect(review).toBeVisible({ timeout: 30_000 })
  await expect(review.getByRole("textbox", { name: "What is wrong" })).toHaveValue(typedReport)
  await expect(review.getByText("Road damage", { exact: true })).toBeVisible()
})

test("home photo button carries a selected photo into the draft photo uploader", async ({ page }) => {
  test.setTimeout(180_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await signInAsDemoCitizen(page)

  await page.goto("/app")
  await expect(page.getByRole("textbox", { name: "What needs fixing in your neighbourhood?" })).toBeVisible({ timeout: 30_000 })
  const chooserPromise = page.waitForEvent("filechooser")
  await page.getByRole("button", { name: "Photo" }).click()
  const chooser = await chooserPromise
  expect(chooser.isMultiple()).toBe(false)
  await chooser.setFiles({ name: "queued-home-photo.png", mimeType: "image/png", buffer: evidencePng })
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })

  await expect(await chooseCategory(page, "Pothole")).toBeChecked()
  await page.getByRole("button", { name: "Send answer" }).click()
  await answer(page, /^Could you tell me a little more\?/, "The pothole is open and unsafe near the crossing.")
  await answer(page, /^You said it is near the crossing\. Is that the place\?/, "Near the demonstration market in Bengaluru")

  const review = page.getByRole("region", { name: "Check your report" })
  await expect(review).toBeVisible({ timeout: 30_000 })
  // The queued photo is waiting in the uploader; nothing is uploaded without consent.
  await expect(review.getByRole("button", { name: "queued-home-photo.png" })).toBeVisible({ timeout: 30_000 })
  await expect(review.getByRole("button", { name: "Remove photo" })).toHaveCount(0)
  await review.getByLabel(/^Keep my photo private/).check()
  await review.getByRole("button", { name: "Add this photo" }).click()
  await expect(review.getByRole("button", { name: "Remove photo" })).toHaveCount(1, { timeout: 30_000 })
  await expect(review.getByAltText("The pothole is open and unsafe near the crossing.").first()).toBeVisible({ timeout: 30_000 })
  await review.locator("summary").filter({ hasText: /^More options$/ }).click()
  await expect(review.getByText("image/png").first()).toBeVisible({ timeout: 30_000 })
})

test("mobile report composer keeps accessible mic, send, and photo controls", async ({ page }) => {
  test.setTimeout(180_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await signInAsDemoCitizen(page)

  // /app/report starts a conversation straight away; there is nothing to choose first.
  await page.goto("/app/report")
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })
  const categories = page.getByRole("group", { name: "What kind of problem is it?" })
  await expect(categories).toBeVisible({ timeout: 30_000 })
  await expect(categories.getByRole("radio")).toHaveCount(9)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeDisabled()
  await expect(await chooseCategory(page, "Pothole")).toBeChecked()
  await page.getByRole("button", { name: "Send answer" }).click()
  await expect(page.locator("form").getByText(/^Could you tell me a little more\?/)).toBeVisible({ timeout: 30_000 })

  const answerBox = page.getByRole("textbox", { name: "Your answer" })
  await expect(answerBox).toBeVisible()
  await expect(page.getByRole("button", { name: "Speak" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Photo" })).toBeVisible()
  await expect(page.getByRole("button", { name: /sample/i })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Send answer" })).toBeDisabled()
  await noHorizontalOverflow(page)

  // Attaching a photo mid-conversation keeps it for the draft.
  const chooserPromise = page.waitForEvent("filechooser")
  await page.getByRole("button", { name: "Photo" }).click()
  await (await chooserPromise).setFiles({ name: "mid-chat.png", mimeType: "image/png", buffer: evidencePng })
  await expect(page.getByText("Attachment saved for this report. It will appear on the complaint draft.")).toBeVisible()

  await answerBox.fill("The road surface is broken beside the bus stop.")
  await expect(page.getByRole("button", { name: "Send answer" })).toBeEnabled()
  await expect(page.getByRole("button", { name: "Speak" })).toBeVisible()
  await page.getByRole("button", { name: "Send answer" }).click()
  await answer(page, /^You said it is beside the bus stop\. Is that the place\?/, "Near the demonstration market in Bengaluru")

  const review = page.getByRole("region", { name: "Check your report" })
  await expect(review).toBeVisible({ timeout: 30_000 })
  await expect(review.getByRole("button", { name: "mid-chat.png" })).toBeVisible({ timeout: 30_000 })
  await expect(review.getByRole("button", { name: "Use my location" })).toBeVisible()
  await review.locator("summary").filter({ hasText: /^More options$/ }).click()
  await review.getByLabel("Latitude").fill("12.9716")
  await review.getByLabel("Longitude").fill("77.5946")
  await expect(review.getByLabel("How the point was chosen")).toHaveValue("manual")
  await expect(review.getByText("Location added")).toBeVisible()
  const photoInput = review.getByLabel("Upload photograph")
  await expect(photoInput).toHaveAttribute("accept", /image\/png/)
  await expect(photoInput).not.toHaveAttribute("accept", /application\/pdf|video\//)
  await expect(review.getByRole("button", { name: "Send my complaint" })).toBeEnabled()
  await noHorizontalOverflow(page)
})

test("Hindi interface can start backend-backed report intake with localized prompts", async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await signInAsDemoCitizen(page, "hi")

  await page.goto("/app/report")
  await expect(page.locator("html")).toHaveAttribute("lang", "hi")
  await page.waitForURL(/\/app\/report\/[^/]+$/, { timeout: 30_000 })

  await expect(page.locator("form").getByText("किस तरह की समस्या है?").first()).toBeVisible({ timeout: 30_000 })
  await expect(await chooseCategory(page, "गड्ढा")).toBeChecked()
  await page.getByRole("button", { name: "उत्तर भेजें" }).click()
  await expect(page.locator("form").getByText("क्या आप थोड़ा और बता सकते हैं? आपको क्या दिख रहा है, और यह कब से है?")).toBeVisible({ timeout: 30_000 })
  const answerBox = page.getByRole("textbox", { name: "आपका उत्तर" })
  await expect(answerBox).toBeVisible()
  await answerBox.fill("सड़क पर बड़ा गड्ढा है और पानी भरा है")
  await page.getByRole("button", { name: "उत्तर भेजें" }).click()
  await expect(page.getByRole("region", { name: "आपकी शिकायत", exact: true }).getByText("सड़क पर बड़ा गड्ढा है और पानी भरा है")).toBeVisible({ timeout: 30_000 })
  await expect(page.locator("form").getByText(/^धन्यवाद। यह कहाँ है/)).toBeVisible({ timeout: 30_000 })
})
