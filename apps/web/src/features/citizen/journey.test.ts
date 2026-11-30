import { describe, expect, it } from "vitest"
import { journey, nextStepFromStatus } from "./journey"

describe("citizen journey", () => {
  it("places a freshly submitted complaint at 'received' waiting for an officer", () => {
    expect(journey("WAITING_FOR_OFFICER")).toEqual({ reached: 1, bucket: "active", needsYou: false, tone: "calm" })
  })

  it("asks the citizen to check once work is reported done", () => {
    expect(journey("CHECK_THE_WORK")).toEqual({ reached: 3, bucket: "needs", needsYou: true, tone: "action" })
  })

  it("completes every stage once the citizen confirmed the fix", () => {
    expect(journey("RESOLVED")).toEqual({ reached: 4, bucket: "done", needsYou: false, tone: "good" })
  })

  it("flags escalated complaints without claiming they are fixed", () => {
    expect(journey("ESCALATED")).toEqual({ reached: 3, bucket: "active", needsYou: false, tone: "alert" })
  })

  it("derives the next step from raw case status when the overview field is missing", () => {
    expect(nextStepFromStatus("ASSIGNED")).toBe("WAITING_FOR_OFFICER")
    expect(nextStepFromStatus("IN_PROGRESS")).toBe("WORK_IN_PROGRESS")
    expect(nextStepFromStatus("AWAITING_CITIZEN_VERIFICATION")).toBe("CHECK_THE_WORK")
    expect(nextStepFromStatus("DISPUTED")).toBe("ESCALATED")
    expect(nextStepFromStatus("CITIZEN_CONFIRMED")).toBe("RESOLVED")
    expect(nextStepFromStatus("CANCELLED")).toBe("CLOSED")
  })
})
