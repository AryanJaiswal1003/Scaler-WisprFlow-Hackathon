import { renderToStaticMarkup } from "react-dom/server"
import { I18nextProvider } from "react-i18next"
import { describe, expect, it } from "vitest"
import i18n from "../i18n"
import { ResponsibilityList } from "./ui"

describe("ResponsibilityList", () => {
  it("shows source-backed routing provenance and uncertainty", async () => {
    await i18n.changeLanguage("en")

    const html = renderToStaticMarkup(
      <I18nextProvider i18n={i18n}>
        <ResponsibilityList
          routing={{
            mode: "source_backed_rules",
            source: "Official-source civic responsibility seed.",
            review_required: true,
            jurisdiction_verified: false,
            sources: [
              {
                id: "bbmp-home-departments-1533",
                title: "BBMP home page: departments and helpline",
                publisher: "Bruhat Bengaluru Mahanagara Palike",
                url: "https://bbmp.gov.in/home",
                accessed_on: "2026-11-29",
                evidence: "Road Infrastructure and 1533 grievance channel.",
              },
            ],
            candidates: [
              {
                rule_id: "bbmp-road-defect",
                agency: "BBMP Road Infrastructure",
                reason: "The source lists Road Infrastructure and civic grievance channels.",
                source_ids: ["bbmp-home-departments-1533"],
                official_channels: ["1533"],
                uncertainty: "Road ownership must still be confirmed.",
              },
            ],
            limitations: ["Manual review remains required."],
          }}
        />
      </I18nextProvider>,
    )

    expect(html).toContain("Source-backed")
    expect(html).toContain("Official channels")
    expect(html).toContain("1533")
    expect(html).toContain("BBMP home page: departments and helpline")
    expect(html).toContain("Still uncertain")
    expect(html).toContain("Road ownership must still be confirmed.")
  })
})
