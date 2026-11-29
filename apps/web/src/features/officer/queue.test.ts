import { describe, expect, it } from "vitest"
import { countBuckets, taskBucket } from "./queue"

describe("officer task buckets", () => {
  it("puts each backend task status into one plain bucket", () => {
    expect(taskBucket("READY")).toBe("ready")
    expect(taskBucket("ASSIGNED")).toBe("ready")
    expect(taskBucket("ACKNOWLEDGED")).toBe("working")
    expect(taskBucket("IN_PROGRESS")).toBe("working")
    expect(taskBucket("BLOCKED_BY_DEPENDENCY")).toBe("waiting")
    expect(taskBucket("COMPLETED")).toBe("done")
    expect(taskBucket("CANCELLED")).toBe("done")
  })

  it("treats an unknown status as something to look at, not as finished", () => {
    expect(taskBucket("SOMETHING_NEW")).toBe("ready")
    expect(taskBucket(undefined)).toBe("ready")
  })

  it("counts tasks per bucket for the desk summary", () => {
    expect(countBuckets([{ status: "READY" }, { status: "IN_PROGRESS" }, { status: "ACKNOWLEDGED" }, { status: "COMPLETED" }])).toEqual({ ready: 1, working: 2, waiting: 0, done: 1 })
  })
})
