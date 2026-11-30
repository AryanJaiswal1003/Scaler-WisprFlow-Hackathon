import { chromium } from "@playwright/test"
import path from "node:path"
import { pathToFileURL } from "node:url"

type Size = { width: string; height: string }

const PDF_SIZE_16_9: Size = { width: "13.333in", height: "7.5in" }

async function launchBrowser() {
  const preferred = (process.env.PLAYWRIGHT_CHANNEL ?? "").trim()
  const channels = [preferred, "chrome", "msedge"].filter(Boolean)
  for (const channel of channels) {
    try {
      return await chromium.launch({ channel })
    } catch {
      // try next channel
    }
  }
  return chromium.launch()
}

async function main() {
  const repoRoot = path.resolve(import.meta.dirname, "..", "..", "..")
  const inPath = path.resolve(repoRoot, "deliverables", "pitch-deck.html")
  const outPath = path.resolve(repoRoot, "deliverables", "3-pitch-deck.pdf")

  const browser = await launchBrowser()
  const page = await browser.newPage({ viewport: { width: 1600, height: 900 } })
  await page.goto(pathToFileURL(inPath).toString(), { waitUntil: "load" })
  await page.emulateMedia({ media: "screen" })
  await page.pdf({
    path: outPath,
    printBackground: true,
    width: PDF_SIZE_16_9.width,
    height: PDF_SIZE_16_9.height,
    preferCSSPageSize: true,
  })
  await browser.close()

  // eslint-disable-next-line no-console
  console.log(`Wrote ${outPath}`)
}

void main()
