import { describe, expect, it } from "vitest"
import { ApiError } from "../../services/api"
import { errorKey, humanThread, mentionsDanger, noticeKey, relativeTime } from "./human"
import { pickVoice } from "../../services/voice"

describe("hearing that someone could get hurt", () => {
  it("notices injuries and live wires in English, Hindi and Kannada", () => {
    expect(mentionsDanger("Big pothole near the bus stop, two bikes fell last week")).toBe(true)
    expect(mentionsDanger("A child got hurt here")).toBe(true)
    expect(mentionsDanger("Wire is hanging and sparking near the school")).toBe(true)
    expect(mentionsDanger("कल यहाँ एक आदमी गिर गया")).toBe(true)
    expect(mentionsDanger("खंभे में करंट आ रहा है")).toBe(true)
    expect(mentionsDanger("ಇಲ್ಲಿ ಅಪಘಾತ ಆಯಿತು")).toBe(true)
  })

  it("stays quiet for an ordinary report", () => {
    expect(mentionsDanger("Garbage not collected in our lane")).toBe(false)
    expect(mentionsDanger("Street light not working for a week")).toBe(false)
    // "fall" inside another word is not a fall.
    expect(mentionsDanger("Waterfall of garbage near the rainfall gauge")).toBe(false)
  })
})

describe("saying when something happened the way people do", () => {
  const now = new Date("2026-11-29T12:00:00Z")
  it("uses minutes, hours and days instead of a timestamp", () => {
    expect(relativeTime("2026-11-29T11:59:40Z", "en", now)).toBe("now")
    expect(relativeTime("2026-11-29T11:15:00Z", "en", now)).toBe("45 minutes ago")
    expect(relativeTime("2026-11-29T09:00:00Z", "en", now)).toBe("3 hours ago")
    expect(relativeTime("2026-11-28T09:00:00Z", "en", now)).toBe("yesterday")
    expect(relativeTime("2026-11-25T09:00:00Z", "en", now)).toBe("4 days ago")
  })

  it("speaks Hindi and Kannada too", () => {
    expect(relativeTime("2026-11-28T09:00:00Z", "hi", now)).toBe("कल")
    expect(relativeTime("2026-11-29T09:00:00Z", "kn", now)).toMatch(/ಗಂಟೆ/)
  })

  it("falls back to a date for old or broken values", () => {
    expect(relativeTime("2026-09-01T09:00:00Z", "en", now)).toMatch(/^1 Sep/)
    expect(relativeTime("not a date", "en", now)).toBe("")
  })
})

describe("explaining a failure in plain words", () => {
  it("tells people when the internet is the problem", () => {
    expect(errorKey(new TypeError("Failed to fetch"))).toBe("c_err_offline")
  })
  it("maps server answers to a calm next step", () => {
    expect(errorKey(new ApiError(409, "Conversation changed; reload before answering", null))).toBe("c_err_changed")
    expect(errorKey(new ApiError(429, "Too many", null))).toBe("c_err_busy")
    expect(errorKey(new ApiError(503, "down", null))).toBe("c_err_server")
    expect(errorKey(new ApiError(422, "Message cannot be blank", null))).toBe("c_err_check")
    expect(errorKey(new Error("?"))).toBe("c_somethingWrong")
  })
})

describe("choosing the most natural reading voice", () => {
  const voice = (name: string, lang: string, localService = true) => ({ name, lang, localService }) as SpeechSynthesisVoice
  it("prefers a natural voice in the exact language", () => {
    const voices = [voice("Lekha", "hi-IN"), voice("Google हिन्दी", "hi-IN", false), voice("Samantha", "en-US")]
    expect(pickVoice(voices, "hi-IN")?.name).toBe("Google हिन्दी")
  })
  it("accepts Android-style language tags and the bare language", () => {
    expect(pickVoice([voice("Kannada", "kn_IN")], "kn-IN")?.name).toBe("Kannada")
    expect(pickVoice([voice("Hindi", "hi")], "hi-IN")?.name).toBe("Hindi")
  })
  it("returns nothing rather than reading Hindi in an English voice", () => {
    expect(pickVoice([voice("Samantha", "en-US")], "hi-IN")).toBeUndefined()
  })
})

describe("a conversation that sounds like a person", () => {
  const words = { intro: "INTRO", care: (category: string) => `CARE:${category}`, danger: "DANGER", understood: (category: string) => `GOT:${category}` }
  const ask = (content: string) => ({ role: "assistant", content })
  const say = (content: string) => ({ role: "user", content })

  it("introduces itself, says what it understood and answers feelings before asking the next question", () => {
    const raw = [ask("What problem?"), say("Big pothole near the bus stop, two bikes fell"), ask("Where is it?")]
    expect(humanThread(raw, { category: "pothole", inferred: true, words }).map((message) => message.content)).toEqual([
      "INTRO", "Big pothole near the bus stop, two bikes fell", "GOT:pothole", "CARE:pothole", "DANGER", "Where is it?",
    ])
  })

  it("keeps a chosen category's question and says the caring line once", () => {
    const raw = [ask("What problem?"), say("garbage"), ask("Tell me more"), say("Rubbish everywhere in our lane"), ask("Where is it?")]
    expect(humanThread(raw, { category: "garbage", inferred: false, words }).map((message) => message.content)).toEqual([
      "INTRO", "What problem?", "garbage", "CARE:garbage", "Tell me more", "Rubbish everywhere in our lane", "Where is it?",
    ])
  })

  it("only greets before the person has said anything", () => {
    expect(humanThread([ask("What problem?")], { words }).map((message) => message.content)).toEqual(["INTRO", "What problem?"])
  })
})

describe("saying an update in the person's language", () => {
  it("looks the notice up by its kind", () => {
    expect(noticeKey("resolution.check.reminder")).toBe("c_note_resolution_check_reminder")
    expect(noticeKey("case.created")).toBe("c_note_case_created")
  })
  it("falls back to the stored text when the kind is unknown", () => {
    expect(noticeKey(null)).toBeNull()
    expect(noticeKey(undefined)).toBeNull()
    expect(noticeKey("weird kind!")).toBeNull()
  })
})
