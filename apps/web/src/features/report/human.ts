// Small pieces that make the helper answer the way a person would: notice
// when someone could get hurt, say "yesterday" instead of a timestamp, and
// explain a failure in words a first-time user can act on.
import { ApiError } from "../../services/api"

// Latin words match whole words only ("fell" but not "waterfall"); Devanagari
// and Kannada words inflect with attached suffixes, so they match as substrings.
const DANGER_LATIN = [
  "fell", "fall", "falls", "fallen", "falling", "hurt", "hurts", "injured", "injury", "injuries", "accident", "accidents",
  "bleeding", "died", "dead", "death", "shock", "sparking", "sparks", "live wire", "electrocuted", "drowned", "drowning",
  "gir gaya", "gir gayi", "chot", "haadsa", "hadsa", "current", "karant",
]
const DANGER_SCRIPT = [
  "गिर", "चोट", "घायल", "हादसा", "दुर्घटना", "करंट", "मौत", "मर गया", "खून",
  "ಬಿದ್ದ", "ಗಾಯ", "ಅಪಘಾತ", "ಕರೆಂಟ್", "ವಿದ್ಯುತ್ ಆಘಾತ", "ಸಾವು", "ರಕ್ತ",
]

export function mentionsDanger(text: string): boolean {
  const lower = text.toLowerCase()
  if (DANGER_SCRIPT.some((word) => lower.includes(word))) return true
  return DANGER_LATIN.some((word) => new RegExp(`(?<![a-z])${word}(?![a-z])`).test(lower))
}

const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/** "45 minutes ago", "yesterday", "4 days ago"; a short date after two weeks. */
export function relativeTime(value: string, language: string, now: Date = new Date()): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ""
  const ago = now.getTime() - date.getTime()
  // Indian conventions: "1 Sept", not "Sep 1".
  const locale = language.includes("-") ? language : `${language}-IN`
  const words = new Intl.RelativeTimeFormat(locale, { numeric: "auto" })
  if (ago < MINUTE) return words.format(0, "second")
  if (ago < HOUR) return words.format(-Math.round(ago / MINUTE), "minute")
  if (ago < DAY) return words.format(-Math.round(ago / HOUR), "hour")
  if (ago < 14 * DAY) return words.format(-Math.max(1, Math.round(ago / DAY)), "day")
  return date.toLocaleDateString(locale, { day: "numeric", month: "short" })
}

/** Translation key for a failure, in words a first-time user can act on. */
export function errorKey(error: unknown): string {
  if (error instanceof TypeError) return "c_err_offline"
  if (error instanceof ApiError) {
    if (error.status === 409) return "c_err_changed"
    if (error.status === 429) return "c_err_busy"
    if (error.status >= 500) return "c_err_server"
    if (error.status === 422 || error.status === 400) return "c_err_check"
  }
  return "c_somethingWrong"
}

export type ThreadMessage = { role: string; content: string; local?: boolean }
type ThreadWords = { intro: string; care: (category: string) => string; danger: string; understood: (category: string) => string }

/**
 * The stored conversation, retold the way a person would: the helper says who
 * it is first, answers what the citizen felt before asking the next thing,
 * and points to 112 once if someone could get hurt. Lines added here are
 * marked `local`; they are not part of the stored record.
 */
export function humanThread(raw: readonly ThreadMessage[], options: { category?: string; inferred?: boolean; words: ThreadWords }): ThreadMessage[] {
  const { category, inferred, words } = options
  const line = (content: string): ThreadMessage => ({ role: "assistant", content, local: true })
  // An inferred category answers the "what kind of problem" question, so that question is not shown.
  const body = inferred && category && raw[0]?.role === "assistant" ? raw.slice(1) : [...raw]
  const thread: ThreadMessage[] = [line(words.intro)]
  let cared = false
  let warned = false
  for (const message of body) {
    thread.push(message)
    if (message.role === "assistant") continue
    if (inferred && category && !cared) thread.push(line(words.understood(category)))
    if (!cared && category) {
      thread.push(line(words.care(category)))
      cared = true
    }
    if (!warned && mentionsDanger(message.content)) {
      thread.push(line(words.danger))
      warned = true
    }
  }
  return thread
}

/** Translation key for a notice kind such as "resolution.check.reminder"; null keeps the stored text. */
export function noticeKey(kind: string | null | undefined): string | null {
  if (!kind || !/^[a-z_]+(\.[a-z_]+)*$/.test(kind)) return null
  return `c_note_${kind.replace(/\./g, "_")}`
}
