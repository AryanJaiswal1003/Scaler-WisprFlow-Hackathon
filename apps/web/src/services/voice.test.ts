import { describe, expect, it } from "vitest"
import { browserSpeechUsable, pickVoiceEngine, speakable, speechLocale, encodeWav } from "./voice"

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

describe("encodeWav", () => {
  it("writes 16 kHz mono 16-bit PCM WAV, the format Wispr Flow accepts", async () => {
    const wav = encodeWav(new Float32Array([0, 1, -1, 0.5]), 16_000)
    expect(wav.type).toBe("audio/wav")
    const raw = await new Promise<ArrayBuffer>((resolve) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result as ArrayBuffer); reader.readAsArrayBuffer(wav) })
    const bytes = new DataView(raw)
    const text = (offset: number) => String.fromCharCode(...new Uint8Array(bytes.buffer, offset, 4))
    expect(text(0)).toBe("RIFF")
    expect(text(8)).toBe("WAVE")
    expect(bytes.getUint32(4, true)).toBe(36 + 8)
    expect(bytes.getUint16(20, true)).toBe(1) // PCM
    expect(bytes.getUint16(22, true)).toBe(1) // mono
    expect(bytes.getUint32(24, true)).toBe(16_000)
    expect(bytes.getUint16(34, true)).toBe(16)
    expect(text(36)).toBe("data")
    expect(bytes.getUint32(40, true)).toBe(8)
    expect([0, 1, 2, 3].map((index) => bytes.getInt16(44 + index * 2, true))).toEqual([0, 32767, -32768, 16383])
  })
})
