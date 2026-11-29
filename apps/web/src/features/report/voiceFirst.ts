// Voice-first helpers: the helper speaks its replies, listens again when the
// person is talking rather than typing, and understands a spoken yes or no.
import { useCallback, useState } from "react"

const YES = new Set(["yes", "yeah", "yep", "yup", "correct", "right", "ok", "okay", "haan", "han", "ha", "haa", "ji", "sahi", "theek", "haudu", "howdu", "houdu", "sari", "हाँ", "हां", "जी", "सही", "ठीक", "ಹೌದು", "ಸರಿ"])
const NO = new Set(["no", "nope", "nahi", "nahin", "nai", "नहीं", "नही", "ना", "illa", "alla", "ಇಲ್ಲ", "ಅಲ್ಲ"])

export type PlaceAnswer = { kind: "yes" } | { kind: "no" } | { kind: "place"; place: string }

/** A reply to "You said it is X. Is that the place?", typed or spoken. */
export function answerToPlace(text: string): PlaceAnswer {
  const trimmed = text.trim()
  const words = trimmed.toLowerCase().replace(/[.,!?।]/g, " ").split(/\s+/).filter(Boolean)
  if (words.length === 0) return { kind: "place", place: trimmed }
  if (NO.has(words[0])) {
    const rest = trimmed.replace(/^\S+?[\s,.!?।]+/u, "").trim()
    return words.length === 1 || !rest ? { kind: "no" } : { kind: "place", place: rest }
  }
  // "Yes, that is the place" counts; a long description that starts with "yes" is a place.
  if (YES.has(words[0]) && words.length <= 5) return { kind: "yes" }
  return { kind: "place", place: trimmed }
}

/** The helper's lines since the person last said something, as one text to read aloud. */
export function latestHelperTurn(thread: readonly { role: string; content: string }[]): string {
  const lines: string[] = []
  for (let index = thread.length - 1; index >= 0 && thread[index].role === "assistant"; index -= 1) lines.unshift(thread[index].content)
  return lines.join(" ")
}

const VOICE_REPLIES_KEY = "nagarsuno.voiceReplies"

/** On unless the person turned it off on this device. */
export function readVoiceReplies(storage: Storage): boolean {
  try {
    return storage.getItem(VOICE_REPLIES_KEY) !== "off"
  } catch {
    return true
  }
}

export function writeVoiceReplies(storage: Storage, on: boolean) {
  try {
    storage.setItem(VOICE_REPLIES_KEY, on ? "on" : "off")
  } catch { /* the choice lasts until the page closes */ }
}

function localStore(): Storage | null {
  try { return window.localStorage } catch { return null }
}

export function useVoiceReplies(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => { const store = localStore(); return store ? readVoiceReplies(store) : true })
  const change = useCallback((next: boolean) => {
    setOn(next)
    const store = localStore()
    if (store) writeVoiceReplies(store, next)
    if (!next && typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel()
  }, [])
  return [on, change]
}

/**
 * Whether the person's last answer was spoken. Kept in memory across page
 * changes so a report started by voice on the home page continues hands-free.
 */
export const voiceSession = { spoken: false }
