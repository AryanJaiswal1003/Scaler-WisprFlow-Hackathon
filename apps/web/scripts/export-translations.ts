// Writes docs/translation-review.csv: every interface string in English, Hindi
// and Kannada side by side, with empty columns for a native speaker's verdict.
// Run: npx tsx scripts/export-translations.ts
import { writeFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { en } from "../src/locales/en"
import { hi } from "../src/locales/hi"
import { kn } from "../src/locales/kn"
import { plain } from "../src/locales/plain"

const here = path.dirname(fileURLToPath(import.meta.url))
const target = path.resolve(here, "../../../docs/translation-review.csv")

const cell = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`
const rows = [["area", "key", "spoken_aloud", "english", "hindi", "kannada", "hindi_ok (yes/no)", "hindi_fix", "kannada_ok (yes/no)", "kannada_fix", "reviewer_notes"]]

// Citizen copy is what Sahayak reads aloud, so it is listed first.
const spoken = /^c_(q_|care_|helper|gotCategory|readBack|vq_|thanks|note_|next_|isItFixed|noVoice|err_|yesThatPlace|orTypePlace)/
for (const key of Object.keys(plain.en) as (keyof typeof plain.en)[]) {
  rows.push(["citizen", key, spoken.test(key) ? "yes" : "", plain.en[key], plain.hi[key], plain.kn[key], "", "", "", "", ""])
}
for (const key of Object.keys(en) as (keyof typeof en)[]) {
  rows.push(["general", key, "", en[key], hi[key], kn[key], "", "", "", "", ""])
}
// A byte-order mark so spreadsheet apps open Devanagari and Kannada as UTF-8.
writeFileSync(target, "﻿" + rows.map((row) => row.map(cell).join(",")).join("\r\n") + "\r\n", "utf8")
console.log(`Wrote ${rows.length - 1} strings to ${path.relative(process.cwd(), target)}`)
