import { expect, test } from "@playwright/test"

test("citizen home keeps long complaint history behind a secondary disclosure", async ({ page }) => {
  test.setTimeout(120_000)
  const apiBase = process.env.NAGARSUNO_API_URL ?? "http://127.0.0.1:8000"
  const marker = `${Date.now()}-${Math.random().toString(36).slice(2)}`
  const credentials = { email: `home-density-${marker}@example.com`, password: "test-password" }

  expect((await page.request.post(`${apiBase}/api/v1/auth/register`, { data: credentials })).status()).toBe(201)
  const login = await page.request.post(`${apiBase}/api/v1/auth/login`, { data: credentials })
  expect(login.status()).toBe(200)
  const session = await login.json() as { access_token: string; refresh_token: string }
  const headers = { Authorization: `Bearer ${session.access_token}` }
  const descriptions: string[] = []

  for (let index = 1; index <= 13; index += 1) {
    const description = `Density regression complaint ${index} ${marker}`
    descriptions.push(description)
    const draft = await page.request.post(`${apiBase}/api/v1/complaint-drafts`, {
      headers,
      data: {
        category: "pothole",
        description,
        location: `Density test lane ${index}`,
        latitude: 12.9716 + index / 10000,
        longitude: 77.5946 + index / 10000,
        location_source: "manual",
        location_uncertainty_m: 25,
      },
    })
    expect(draft.status()).toBe(201)
    const draftBody = await draft.json() as { id: string; version: number }
    expect((await page.request.post(`${apiBase}/api/v1/complaint-drafts/${draftBody.id}/confirm?version=${draftBody.version}`, { headers })).status()).toBe(200)
    expect((await page.request.post(`${apiBase}/api/v1/cases`, {
      headers: { ...headers, "Idempotency-Key": `home-density-${marker}-${index}` },
      data: { draft_id: draftBody.id },
    })).status()).toBe(201)
  }

  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    sessionStorage.setItem("nagarsuno.refresh", token)
  }, session.refresh_token)
  await page.goto("/app")
  await expect(page.getByRole("heading", { name: "What needs fixing in your neighbourhood?", exact: true })).toBeVisible({ timeout: 30_000 })

  await page.locator("#active-reports summary").click()
  await expect(page.getByRole("link", { name: descriptions[12], exact: true })).toBeVisible()
  await expect(page.getByRole("link", { name: descriptions[0], exact: true })).toHaveCount(0)

  await page.getByText("More complaints (1)").click()
  await expect(page.getByRole("link", { name: descriptions[0], exact: true })).toBeVisible()
})
