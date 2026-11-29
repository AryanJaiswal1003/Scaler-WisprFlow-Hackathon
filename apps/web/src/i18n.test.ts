import { describe, expect, it } from "vitest"
import i18n, { normalizeInterfaceLanguage, resolveInterfaceLanguage } from "./i18n"

describe("interface language resolution", () => {
  it("resolves regional browser language tags to supported interface languages", () => {
    expect(resolveInterfaceLanguage({ candidates: ["en-CA"] })).toBe("en")
    expect(resolveInterfaceLanguage({ candidates: ["hi-IN", "en-CA"] })).toBe("hi")
    expect(normalizeInterfaceLanguage("kn-IN")).toBe("kn")
  })

  it("uses English when no supported preference is available", () => {
    expect(resolveInterfaceLanguage({ candidates: ["fr-CA"] })).toBe("en")
    expect(normalizeInterfaceLanguage("fr-CA")).toBeNull()
  })

  it("lets an explicit user choice override browser preferences", () => {
    expect(resolveInterfaceLanguage({ stored: "kn", candidates: ["hi-IN"] })).toBe("kn")
  })

  it("updates the document language after a manual language change", async () => {
    await i18n.changeLanguage("hi")

    expect(document.documentElement.lang).toBe("hi")
    await i18n.changeLanguage("en")
  })
})
