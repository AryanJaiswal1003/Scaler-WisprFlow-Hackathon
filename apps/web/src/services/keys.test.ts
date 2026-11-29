import { parseFrames } from "./api"
import { detailOf, rememberKey } from "./keys"

function memory(): Storage {
  const values = new Map<string, string>()
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => { values.set(key, value) },
    removeItem: (key) => { values.delete(key) },
    clear: () => { values.clear() },
    key: (index) => [...values.keys()][index] ?? null,
    get length() { return values.size },
  }
}

describe("operation keys", () => {
  it("reuses the key for the same logical operation", () => {
    const storage = memory()
    const first = rememberKey(storage, "case:draft:1")
    expect(rememberKey(storage, "case:draft:1")).toBe(first)
    expect(rememberKey(storage, "case:draft:2")).not.toBe(first)
  })
})

describe("event frames", () => {
  it("reads named events and keeps an unfinished frame", () => {
    const parsed = parseFrames("event: notifications.sync\ndata: {\"schema_version\":1}\n\n: keep-alive\n\nevent: case.activity\n")
    expect(parsed.events).toEqual([{ event: "notifications.sync", data: "{\"schema_version\":1}" }])
    expect(parsed.rest).toBe("event: case.activity\n")
  })
})

describe("API errors", () => {
  it("reads a string detail and field messages without inferring workflow state", () => {
    expect(detailOf({ detail: "Draft changed; review again" })).toBe("Draft changed; review again")
    expect(detailOf({ detail: [{ loc: ["body", "description"], msg: "String should have at least 10 characters" }] })).toContain("10 characters")
    expect(detailOf({ unexpected: true })).toBe("")
  })
})
