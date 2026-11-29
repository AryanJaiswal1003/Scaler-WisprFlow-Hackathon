// Maps backend case state onto the four plain stages a citizen sees:
// Received → With officer → Work done → You check.
export type NextStep = "WAITING_FOR_OFFICER" | "WORK_IN_PROGRESS" | "CHECK_THE_WORK" | "RESOLVED" | "ESCALATED" | "CLOSED"
export type Journey = { reached: number; bucket: "needs" | "active" | "done"; needsYou: boolean; tone: "calm" | "action" | "good" | "alert" }

export const JOURNEY_STAGES = ["c_stage_received", "c_stage_officer", "c_stage_work", "c_stage_check"] as const

const TABLE: Record<NextStep, Journey> = {
  WAITING_FOR_OFFICER: { reached: 1, bucket: "active", needsYou: false, tone: "calm" },
  WORK_IN_PROGRESS: { reached: 2, bucket: "active", needsYou: false, tone: "calm" },
  CHECK_THE_WORK: { reached: 3, bucket: "needs", needsYou: true, tone: "action" },
  ESCALATED: { reached: 3, bucket: "active", needsYou: false, tone: "alert" },
  RESOLVED: { reached: 4, bucket: "done", needsYou: false, tone: "good" },
  CLOSED: { reached: 4, bucket: "done", needsYou: false, tone: "calm" },
}

export function journey(step: NextStep): Journey {
  return TABLE[step] ?? TABLE.WAITING_FOR_OFFICER
}

export function nextStepFromStatus(status: string | null | undefined): NextStep {
  switch (status) {
    case "AWAITING_CITIZEN_VERIFICATION":
    case "CITIZEN_VERIFICATION_PENDING":
      return "CHECK_THE_WORK"
    case "IN_PROGRESS":
    case "ACKNOWLEDGED":
    case "RESPONSE_RECORDED":
    case "BLOCKED_BY_DEPENDENCY":
      return "WORK_IN_PROGRESS"
    case "DISPUTED":
    case "CITIZEN_DISPUTES":
    case "ESCALATION_DRAFTED":
      return "ESCALATED"
    case "CITIZEN_CONFIRMED":
    case "CONFIRMED":
    case "RESOLVED":
      return "RESOLVED"
    case "CLOSED":
    case "CANCELLED":
    case "ADMINISTRATIVELY_CLOSED":
      return "CLOSED"
    default:
      return "WAITING_FOR_OFFICER"
  }
}

export function isNextStep(value: unknown): value is NextStep {
  return typeof value === "string" && value in TABLE
}
