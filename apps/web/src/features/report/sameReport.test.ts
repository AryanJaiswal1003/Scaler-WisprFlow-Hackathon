import { describe, expect, it } from "vitest"
import { sameReportKey } from "./sameReport"

describe("sameReportKey", () => {
  it("says the photo looks alike when the photos matched", () => {
    expect(sameReportKey({ match: "photo", yours: false })).toBe("c_same_photo")
  })
  it("says the words sound alike when only the text matched", () => {
    expect(sameReportKey({ match: "words", yours: false })).toBe("c_same_words")
  })
  it("reminds people of their own earlier report", () => {
    expect(sameReportKey({ match: "photo", yours: true })).toBe("c_same_yours")
  })
})
