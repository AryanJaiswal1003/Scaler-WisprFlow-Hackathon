const STORAGE_KEY = "nagarsuno.operations"

export function rememberKey(storage: Storage, scope: string): string {
  const parsed: unknown = JSON.parse(storage.getItem(STORAGE_KEY) ?? "{}")
  const map = parsed && typeof parsed === "object" ? parsed as Record<string, unknown> : {}
  const existing = map[scope]
  if (typeof existing === "string" && existing.length > 0) return existing
  const created = crypto.randomUUID()
  map[scope] = created
  storage.setItem(STORAGE_KEY, JSON.stringify(map))
  return created
}

export function detailOf(body: unknown): string {
  if (!body || typeof body !== "object" || !("detail" in body)) return ""
  const detail = body.detail
  if (typeof detail === "string") return detail
  if (!Array.isArray(detail)) return ""
  return detail.flatMap((item) => {
    if (!item || typeof item !== "object" || !("msg" in item) || typeof item.msg !== "string") return []
    return [item.msg]
  }).join(" ")
}
