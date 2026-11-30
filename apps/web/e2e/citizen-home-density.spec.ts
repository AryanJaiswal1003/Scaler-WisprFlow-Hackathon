import { expect, test } from "@playwright/test"

test("citizen home keeps a long complaint history behind \"Show more\" and filters it by stage", async ({ page }) => {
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
  const caseIds: string[] = []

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
    const created = await page.request.post(`${apiBase}/api/v1/cases`, {
      headers: { ...headers, "Idempotency-Key": `home-density-${marker}-${index}` },
      data: { draft_id: draftBody.id },
    })
    expect(created.status()).toBe(201)
    caseIds.push(((await created.json()) as { id: string }).id)
  }
  // One complaint is withdrawn by the citizen so the "Done" tab has server-backed content.
  expect((await page.request.post(`${apiBase}/api/v1/cases/${caseIds[0]}/cancellation`, {
    headers,
    data: { reason: "Duplicate of a neighbour's report" },
  })).status()).toBe(200)

  await page.addInitScript((token) => {
    sessionStorage.setItem("nagarsuno.interface", "en")
    if (!sessionStorage.getItem("nagarsuno.refresh")) sessionStorage.setItem("nagarsuno.refresh", token)
  }, session.refresh_token)
  await page.goto("/app")
  await expect(page.getByRole("heading", { name: "What needs fixing today?", exact: true, level: 1 })).toBeVisible({ timeout: 30_000 })

  const mine = page.getByRole("region", { name: "My complaints" })
  const tabs = mine.getByRole("tablist", { name: "My complaints" })
  const complaintLink = (description: string) => mine.getByRole("link", { name: description, exact: true })
  const listed = mine.getByRole("link").filter({ hasText: marker })

  const showMore = mine.getByRole("button", { name: /^Show more/ })

  // All: the newest six are shown first; the older history sits behind "Show more".
  await expect(tabs.getByRole("tab", { name: /^All/ })).toHaveAttribute("aria-selected", "true")
  await expect(tabs.getByRole("tab", { name: /^All/ })).toContainText("13")
  await expect(listed).toHaveCount(6, { timeout: 30_000 })
  for (const description of descriptions.slice(7)) await expect(complaintLink(description)).toBeVisible()
  await expect(complaintLink(descriptions[0])).toHaveCount(0)
  await expect(showMore).toHaveText("Show more (7)")
  await showMore.click()
  await expect(listed).toHaveCount(12)
  await expect(showMore).toHaveText("Show more (1)")
  await showMore.click()
  await expect(listed).toHaveCount(13)
  await expect(showMore).toHaveCount(0)
  for (const description of descriptions) await expect(complaintLink(description)).toBeVisible()

  await expect(tabs.getByRole("tab", { name: /^In progress/ })).toContainText("12")
  await expect(tabs.getByRole("tab", { name: /^Done/ })).toContainText("1")
  await expect(tabs.getByRole("tab", { name: /^Needs you/ })).toContainText("0")

  // Switching tab filters by stage and starts again from the first page.
  await tabs.getByRole("tab", { name: /^In progress/ }).click()
  await expect(tabs.getByRole("tab", { name: /^In progress/ })).toHaveAttribute("aria-selected", "true")
  await expect(listed).toHaveCount(6)
  await expect(showMore).toHaveText("Show more (6)")
  await expect(complaintLink(descriptions[12])).toBeVisible()
  await showMore.click()
  await expect(listed).toHaveCount(12)
  await expect(showMore).toHaveCount(0)
  await expect(complaintLink(descriptions[0])).toHaveCount(0)

  await tabs.getByRole("tab", { name: /^Done/ }).click()
  await expect(listed).toHaveCount(1)
  await expect(complaintLink(descriptions[0])).toBeVisible()
  await expect(mine.getByText("Closed").first()).toBeVisible()
  await expect(showMore).toHaveCount(0)

  await tabs.getByRole("tab", { name: /^Needs you/ }).click()
  await expect(listed).toHaveCount(0)
  await expect(mine.getByText("Nothing here right now.")).toBeVisible()

  await tabs.getByRole("tab", { name: /^All/ }).click()
  await expect(listed).toHaveCount(6)
  await expect(complaintLink(descriptions[8])).toBeVisible()
  await complaintLink(descriptions[8]).click()
  await expect(page).toHaveURL(new RegExp(`/app/complaints/${caseIds[8]}$`))
  await expect(page.getByRole("heading", { name: descriptions[8], level: 1 })).toBeVisible({ timeout: 30_000 })
})
