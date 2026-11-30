import { describe, expect, it } from "vitest"
import { answerToPlace, latestHelperTurn, readVoiceReplies, writeVoiceReplies } from "./voiceFirst"

describe("answering 'Is that the place?' out loud", () => {
  it("hears yes in English, Hindi and Kannada", () => {
    for (const said of ["yes", "Yes, that is the place", "yeah", "correct", "haan", "haan ji", "हाँ", "हां सही है", "जी हाँ", "ಹೌದು", "ಹೌದು ಸರಿ", "sari"]) {
      expect(answerToPlace(said), said).toEqual({ kind: "yes" })
    }
  })

  it("hears a plain no", () => {
    for (const said of ["no", "No.", "nahi", "नहीं", "ಇಲ್ಲ", "illa"]) {
      expect(answerToPlace(said), said).toEqual({ kind: "no" })
    }
  })

  it("keeps the place when someone says no and then names it", () => {
    expect(answerToPlace("No, it is near the Hanuman temple")).toEqual({ kind: "place", place: "it is near the Hanuman temple" })
    expect(answerToPlace("नहीं, स्कूल के पास")).toEqual({ kind: "place", place: "स्कूल के पास" })
  })

  it("treats anything else as the place itself", () => {
    expect(answerToPlace("Opposite the ration shop")).toEqual({ kind: "place", place: "Opposite the ration shop" })
    // A long sentence that only happens to start with "yes" is not a bare yes.
    expect(answerToPlace("yes it is behind the government school near the big tank")).toEqual({ kind: "place", place: "yes it is behind the government school near the big tank" })
  })
})

describe("what the helper says out loud next", () => {
  const ask = (content: string) => ({ role: "assistant", content })
  const say = (content: string) => ({ role: "user", content })

  it("reads only the helper's lines since the person last spoke", () => {
    expect(latestHelperTurn([ask("Hello"), say("pothole"), ask("Understood"), ask("Where is it?")])).toBe("Understood Where is it?")
  })

  it("reads the greeting and first question before anyone has spoken", () => {
    expect(latestHelperTurn([ask("Hello, I am Sahayak."), ask("What problem?")])).toBe("Hello, I am Sahayak. What problem?")
  })

  it("has nothing to say right after the person spoke", () => {
    expect(latestHelperTurn([ask("Hello"), say("pothole")])).toBe("")
  })
})

describe("remembering whether the helper speaks aloud", () => {
  function memoryStorage() {
    const data = new Map<string, string>()
    return { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => void data.set(key, value) } as Storage
  }

  it("speaks by default, because this is a voice-first app", () => {
    expect(readVoiceReplies(memoryStorage())).toBe(true)
  })

  it("remembers when someone turns it off and on again", () => {
    const storage = memoryStorage()
    writeVoiceReplies(storage, false)
    expect(readVoiceReplies(storage)).toBe(false)
    writeVoiceReplies(storage, true)
    expect(readVoiceReplies(storage)).toBe(true)
  })

  it("still speaks when storage is blocked", () => {
    const blocked = { getItem: () => { throw new Error("blocked") }, setItem: () => { throw new Error("blocked") } } as unknown as Storage
    expect(readVoiceReplies(blocked)).toBe(true)
    expect(() => writeVoiceReplies(blocked, false)).not.toThrow()
  })
})
