import { describe, expect, it } from "vitest"
import i18n from "../i18n"
import { plain } from "./plain"

const placeholders = (text: string) => [...text.matchAll(/\{\{(\w+)\}\}/g)].map((match) => match[1]).sort()

describe("plain-language citizen copy", () => {
  it("has every English key in Hindi and Kannada with the same placeholders", () => {
    for (const language of ["hi", "kn"] as const) {
      for (const [key, english] of Object.entries(plain.en)) {
        const translated = plain[language][key as keyof typeof plain.en]
        expect(translated, `${language}.${key}`).toBeTruthy()
        expect(placeholders(translated), `${language}.${key}`).toEqual(placeholders(english))
      }
    }
  })

  it("is served through i18n in the selected language", async () => {
    await i18n.changeLanguage("hi")
    expect(i18n.t("c_startReport")).toBe(plain.hi.c_startReport)
    await i18n.changeLanguage("en")
    expect(i18n.t("c_startReport")).toBe("Report a problem")
  })
})
