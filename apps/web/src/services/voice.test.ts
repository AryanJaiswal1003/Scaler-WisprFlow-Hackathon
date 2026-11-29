import { describe, expect, it } from "vitest"
import { browserSpeechUsable, pickVoiceEngine, speakable, speechLocale } from "./voice"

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

describe("browser speech that only looks available", () => {
  it("uses the browser's speech recognition when it exists and has not failed", () => {
    expect(browserSpeechUsable({ hasApi: true, failed: false })).toBe(true)
  })
  it("stops offering it once the speech service failed in this browser (Brave has the API but no service)", () => {
    expect(browserSpeechUsable({ hasApi: true, failed: true })).toBe(false)
  })
  it("does not offer it without the API", () => {
    expect(browserSpeechUsable({ hasApi: false, failed: false })).toBe(false)
  })
})

describe("text prepared for a voice", () => {
  it("reads the emergency number digit by digit, the way people say it", () => {
    expect(speakable("If anyone needs help right now, call 112 first.")).toBe("If anyone needs help right now, call 1 1 2 first.")
    expect(speakable("पहले 112 पर फ़ोन करें")).toBe("पहले 1 1 2 पर फ़ोन करें")
  })
  it("leaves other numbers alone", () => {
    expect(speakable("Reported 3 hours ago, case 1120")).toBe("Reported 3 hours ago, case 1120")
  })
})
