import { detailOf } from "./keys"

const REFRESH_KEY = "nagarsuno.refresh"
export const API_BASE = import.meta.env.VITE_API_BASE ?? ""

let accessToken: string | null = null
let refreshToken: string | null = null
let refreshing: Promise<boolean | "stale"> | null = null

const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("nagarsuno-auth")
channel?.addEventListener("message", (event: MessageEvent<{ type?: string; accessToken?: string; refreshToken?: string; failedToken?: string }>) => {
  if (event.data?.type === "logout") {
    const stored = sessionStorage.getItem(REFRESH_KEY)
    if (event.data.failedToken && stored && stored !== event.data.failedToken) return
    accessToken = null
    refreshToken = null
    sessionStorage.removeItem(REFRESH_KEY)
  }
  if (event.data?.type === "session" && event.data.refreshToken) {
    accessToken = event.data.accessToken ?? null
    refreshToken = event.data.refreshToken
    sessionStorage.setItem(REFRESH_KEY, refreshToken)
  }
})

export class ApiError extends Error {
  readonly status: number
  readonly body: unknown
  constructor(status: number, message: string, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

export type SessionResponse = {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  role: string
}

export function hydrateSession() {
  refreshToken = sessionStorage.getItem(REFRESH_KEY)
}

export function adoptSession(session: SessionResponse) {
  accessToken = session.access_token
  refreshToken = session.refresh_token
  sessionStorage.setItem(REFRESH_KEY, session.refresh_token)
  channel?.postMessage({ type: "session", accessToken, refreshToken })
}

export function clearSession(failedToken?: string) {
  const stored = sessionStorage.getItem(REFRESH_KEY)
  if (failedToken && stored && stored !== failedToken) {
    refreshToken = stored
    return
  }
  accessToken = null
  refreshToken = null
  sessionStorage.removeItem(REFRESH_KEY)
  channel?.postMessage({ type: "logout", failedToken })
}

async function rotate(attempt = 0): Promise<boolean> {
  if (!refreshToken) return false
  if (!refreshing) {
    const current = refreshToken
    refreshing = fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: current }),
    }).then(async (response) => {
      if (!response.ok) {
        const stored = sessionStorage.getItem(REFRESH_KEY)
        if (stored && stored !== current) {
          refreshToken = stored
          return "stale"
        }
        if (refreshToken === current) clearSession(current)
        return false
      }
      adoptSession(await response.json() as SessionResponse)
      return true
    }).finally(() => {
      refreshing = null
    })
  }
  const result = await refreshing
  if (result === "stale" && attempt < 1) return rotate(attempt + 1)
  return result === true
}

async function parse(response: Response): Promise<unknown> {
  if (response.status === 204) return null
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text) as unknown
  } catch {
    return { detail: text }
  }
}

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers)
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`)
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json")
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (response.status === 401 && retry && refreshToken && !path.endsWith("/auth/refresh")) {
    if (await rotate()) return api<T>(path, init, false)
  }
  const body = await parse(response)
  if (!response.ok) throw new ApiError(response.status, detailOf(body) || response.statusText, body)
  return body as T
}

export async function apiText(path: string): Promise<string> {
  const headers = new Headers()
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`)
  const response = await fetch(`${API_BASE}${path}`, { headers })
  if (!response.ok) {
    const body = await parse(response)
    throw new ApiError(response.status, detailOf(body) || response.statusText, body)
  }
  return response.text()
}

export async function apiBlob(path: string, retry = true): Promise<Blob> {
  const headers = new Headers()
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`)
  const response = await fetch(`${API_BASE}${path}`, { headers })
  if (response.status === 401 && retry && refreshToken) {
    if (await rotate()) return apiBlob(path, false)
  }
  if (!response.ok) {
    const body = await parse(response)
    throw new ApiError(response.status, detailOf(body) || response.statusText, body)
  }
  return response.blob()
}

export async function authHeaders(): Promise<Record<string, string>> {
  if (!accessToken && refreshToken) await rotate()
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {}
}

export type ServerEvent = { event: string; data: string }

export function parseFrames(buffer: string): { events: ServerEvent[]; rest: string } {
  const parts = buffer.split("\n\n")
  const rest = parts.pop() ?? ""
  const events: ServerEvent[] = []
  for (const part of parts) {
    let event = "message"
    const data: string[] = []
    for (const line of part.split("\n")) {
      if (line.startsWith(":")) continue
      if (line.startsWith("event:")) event = line.slice(6).trim()
      else if (line.startsWith("data:")) data.push(line.slice(5).trim())
    }
    if (data.length > 0) events.push({ event, data: data.join("\n") })
  }
  return { events, rest }
}

async function fetchAuthed(path: string, init: RequestInit, retry: boolean): Promise<Response> {
  const headers = new Headers(init.headers)
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`)
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (response.status === 401 && retry && refreshToken && !path.endsWith("/auth/refresh")) {
    if (await rotate()) return fetchAuthed(path, init, false)
  }
  return response
}

export async function openEventStream(path: string, signal: AbortSignal, onEvent: (event: ServerEvent) => void) {
  const response = await fetchAuthed(path, { signal, headers: { Accept: "text/event-stream" } }, true)
  if (!response.ok || !response.body) {
    const body = await parse(response)
    throw new ApiError(response.status, detailOf(body) || response.statusText, body)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let rest = ""
  while (true) {
    const read = await reader.read()
    if (read.done) break
    rest += decoder.decode(read.value, { stream: true })
    const parsed = parseFrames(rest)
    rest = parsed.rest
    for (const event of parsed.events) onEvent(event)
  }
}

export async function restoreSession(): Promise<boolean> {
  hydrateSession()
  if (!refreshToken) return false
  return rotate()
}
