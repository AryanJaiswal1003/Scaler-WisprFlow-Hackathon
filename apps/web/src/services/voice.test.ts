import { describe, expect, it } from "vitest"
import { pickVoiceEngine, speechLocale } from "./voice"

describe("voice engine choice", () => {
  it("prefers the configured server provider over the browser", () => {
    expect(pickVoiceEngine({ serverAvailable: true, browserRecognition: true })).toBe("server")
  })

  it("falls back to browser speech recognition when no provider is configured", () => {
    expect(pickVoiceEngine({ serverAvailable: false, browserRecognition: true })).toBe("browser")
  })

  it("reports no engine when neither is available so the UI can offer typing", () => {
    expect(pickVoiceEngine({ serverAvailable: false, browserRecognition: false })).toBe("none")
  })
})

describe("speech locale", () => {
  it("maps interface languages to Indian speech locales", () => {
    expect(speechLocale("en")).toBe("en-IN")
    expect(speechLocale("hi")).toBe("hi-IN")
    expect(speechLocale("kn")).toBe("kn-IN")
  })

  it("defaults unknown languages to Indian English", () => {
    expect(speechLocale("fr")).toBe("en-IN")
    expect(speechLocale(undefined)).toBe("en-IN")
  })
})
