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
  const conversationId = ((await created.json()) as { id: string }).id

  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    // Only seed once: the app rotates the refresh token, so a reload must keep the rotated one.
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", token)
  }, session.refresh_token)
  await page.goto("/app")

  const finish = page.getByRole("region", { name: "Finish your report" })
  await expect(finish).toBeVisible({ timeout: 30_000 })
  await expect(finish.getByText("You started these but did not send them.")).toBeVisible()
  const unfinished = finish.getByRole("listitem").filter({ has: page.locator(`a[href="/app/report/${conversationId}"]`) })
  await expect(unfinished).toHaveCount(1)
  await unfinished.getByRole("button", { name: "Discard" }).click()

  // The unfinished report leaves the home list...
  await expect(unfinished).toHaveCount(0, { timeout: 30_000 })
  await expect(page.getByRole("heading", { name: "Finish your report" })).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole("heading", { name: "What needs fixing today?", level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("heading", { name: "Finish your report" })).toHaveCount(0)

  // ...but the conversation record is retained on the server, marked cancelled.
  const retained = await page.request.get(`${apiBase}/api/v1/conversations/${conversationId}`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
  })
  expect(retained.status()).toBe(200)
  const record = await retained.json() as { id: string; state: { status?: string; pending?: string; question?: string } }
  expect(record.id).toBe(conversationId)
  expect(record.state.status).toBe("CANCELLED")
  expect(record.state.pending).toBe("cancelled")
  expect(record.state.question).toBe("This report intake was cancelled.")
  const listed = await page.request.get(`${apiBase}/api/v1/conversations`, { headers: { Authorization: `Bearer ${session.access_token}` } })
  expect(listed.status()).toBe(200)
  expect((await listed.json() as { id: string; status: string }[]).find((item) => item.id === conversationId)?.status).toBe("CANCELLED")
})
