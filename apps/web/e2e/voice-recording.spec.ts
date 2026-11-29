import { expect, test } from "@playwright/test"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { serverVoices } from "./voice-helpers"

// Server speech with a real microphone stream: Chromium's fake microphone plays
// a generated WAV, so MediaRecorder and the loudness-based pause detection run
// on real audio. Speech-to-text itself is answered by a stub (no provider key),
// which also checks the upload is the 16 kHz WAV that Wispr Flow requires.

// Two seconds of a voice-like tone, then three of silence, as 16 kHz mono WAV.
function speechLikeWav(): string {
  const rate = 16_000
  const samples = rate * 5
  const data = Buffer.alloc(samples * 2)
  for (let index = 0; index < samples; index += 1) {
    const t = index / rate
    const value = t < 2 ? Math.sin(2 * Math.PI * 220 * t) * 0.5 * (0.6 + 0.4 * Math.sin(2 * Math.PI * 3 * t)) : 0
    data.writeInt16LE(Math.round(value * 32_767), index * 2)
  }
  const header = Buffer.alloc(44)
  header.write("RIFF", 0); header.writeUInt32LE(36 + data.length, 4); header.write("WAVE", 8)
  header.write("fmt ", 12); header.writeUInt32LE(16, 16); header.writeUInt16LE(1, 20); header.writeUInt16LE(1, 22)
  header.writeUInt32LE(rate, 24); header.writeUInt32LE(rate * 2, 28); header.writeUInt16LE(2, 32); header.writeUInt16LE(16, 34)
  header.write("data", 36); header.writeUInt32LE(data.length, 40)
  const file = path.join(mkdtempSync(path.join(tmpdir(), "nagarsuno-voice-")), "speech-like.wav")
  writeFileSync(file, Buffer.concat([header, data]))
  return file
}

test.use({
  launchOptions: {
    executablePath: process.env.NAGARSUNO_PLAYWRIGHT_EXECUTABLE || undefined,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", `--use-file-for-fake-audio-capture=${speechLikeWav()}`],
  },
})

test("recording stops by itself after the person stops talking, and the words are sent", async ({ page }) => {
  test.setTimeout(120_000)
  await page.addInitScript(() => { localStorage.setItem("nagarsuno.interface", "en"); sessionStorage.setItem("nagarsuno.interface", "en") })
  await serverVoices(page, { output: false, input: true })
  let upload = Buffer.alloc(0)
  await page.route("**/api/v1/voice/transcribe", async (route) => {
    upload = route.request().postDataBuffer() ?? Buffer.alloc(0)
    await route.fulfill({ json: { mode: "deepgram", audio_processed: true, transcript: "Big pothole near the bus stand", speech: {}, raw_audio_retained: false } })
  })
  await page.goto("/")
  const started = Date.now()
  await page.getByRole("button", { name: "Tap and speak" }).click()
  // Nobody taps Stop: the pause after the tone ends the recording, and the words go straight into a report.
  await page.waitForURL(/\/app\/report\//, { timeout: 30_000 })
  expect(upload.length).toBeGreaterThan(1_000)
  // The browser recorded WebM; the upload is converted to 16 kHz mono WAV (what Wispr Flow accepts) and names the language.
  const form = upload.toString("latin1")
  expect(form).toContain('filename="dictation.wav"')
  expect(form).toContain("Content-Type: audio/wav")
  const wav = upload.subarray(upload.indexOf("RIFF"))
  expect(wav.toString("latin1", 8, 12)).toBe("WAVE")
  expect(wav.readUInt16LE(22)).toBe(1)
  expect(wav.readUInt32LE(24)).toBe(16_000)
  expect(form).toMatch(/name="language"\r\n\r\nen\r\n/)
  expect(Date.now() - started).toBeLessThan(15_000)
  await expect(page.getByText("Big pothole near the bus stand")).toBeVisible({ timeout: 20_000 })
})
