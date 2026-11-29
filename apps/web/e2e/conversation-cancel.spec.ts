import { expect, test } from "@playwright/test"

test("citizen can cancel an unfinished report without deleting the retained conversation record", async ({ page }) => {
  test.setTimeout(120_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const credentials = { email: `cancel-browser-${Date.now()}@example.com`, password: "test-password" }

  const registered = await page.request.post(`${apiBase}/api/v1/auth/register`, { data: credentials })
  expect(registered.status()).toBe(201)
  const sessionResponse = await page.request.post(`${apiBase}/api/v1/auth/login`, { data: credentials })
  expect(sessionResponse.status()).toBe(200)
  const session = await sessionResponse.json() as { access_token: string; refresh_token: string }

  const policy = await page.request.get(`${apiBase}/api/v1/privacy/policy`)
  expect(policy.status()).toBe(200)
  const policyVersion = ((await policy.json()) as { version: string }).version
  expect((await page.request.post(`${apiBase}/api/v1/users/me/consents`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    data: { purpose: "CONVERSATION_STORAGE", granted: true, policy_version: policyVersion },
  })).status()).toBe(201)
  const created = await page.request.post(`${apiBase}/api/v1/conversations`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    data: { language: "en" },
  })
  expect(created.status()).toBe(201)

  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.refresh", token)
  }, session.refresh_token)
  await page.goto("/app")

  await expect(page.locator("summary").filter({ hasText: /^Continue a report/ })).toBeVisible({ timeout: 30_000 })
  await page.locator("summary").filter({ hasText: /^Continue a report/ }).click()
  await expect(page.getByRole("button", { name: "Cancel this unfinished report" })).toBeVisible()
  await page.getByRole("button", { name: "Cancel this unfinished report" }).click()

  await expect(page.getByRole("main").locator("p").filter({ hasText: "Cancelled intake" }).first()).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("button", { name: "Cancel this unfinished report" })).toHaveCount(0)
  await expect(page.getByRole("main").locator("p").filter({ hasText: "This report intake was cancelled." }).first()).toBeVisible()
})
