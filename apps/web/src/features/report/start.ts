import type { Consent, Conversation, Policy } from "../../domain"
import { latestGranted } from "../../domain"
import { api } from "../../services/api"

export const QUICK_TEXT_PREFIX = "nagarsuno.quickText:"

/**
 * Starts a report conversation and remembers the citizen's first words so the
 * report page sends them as the opening message (the backend infers the
 * category from free text, so nothing the citizen said is lost).
 */
export async function startReport({ text, language }: { text?: string; language: string }): Promise<string> {
  const [policy, consents] = await Promise.all([
    api<Policy>("/api/v1/privacy/policy"),
    api<Consent[]>("/api/v1/users/me/consents"),
  ])
  if (!latestGranted(consents, "CONVERSATION_STORAGE")) {
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "CONVERSATION_STORAGE", granted: true, policy_version: policy.version }) })
  }
  const created = await api<Conversation>("/api/v1/conversations", { method: "POST", body: JSON.stringify({ language }) })
  const trimmed = text?.trim()
  if (trimmed) {
    try { sessionStorage.setItem(`${QUICK_TEXT_PREFIX}${created.id}`, trimmed) } catch { /* the citizen can retype */ }
  }
  return created.id
}

export function takeQuickText(conversationId: string): string {
  try {
    const key = `${QUICK_TEXT_PREFIX}${conversationId}`
    const value = sessionStorage.getItem(key) ?? ""
    sessionStorage.removeItem(key)
    return value
  } catch {
    return ""
  }
}
