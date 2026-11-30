// Plain buckets for the officer desk: what can I start, what am I doing,
// what is waiting on someone else, what is finished.
export type TaskBucket = "ready" | "working" | "waiting" | "done"

export const TASK_BUCKETS: readonly TaskBucket[] = ["ready", "working", "waiting", "done"]

export function taskBucket(status: string | null | undefined): TaskBucket {
  switch (status) {
    case "ACKNOWLEDGED":
    case "IN_PROGRESS":
      return "working"
    case "BLOCKED_BY_DEPENDENCY":
      return "waiting"
    case "COMPLETED":
    case "CANCELLED":
      return "done"
    default:
      return "ready"
  }
}

export function countBuckets(tasks: readonly { status?: string | null }[]): Record<TaskBucket, number> {
  const counts: Record<TaskBucket, number> = { ready: 0, working: 0, waiting: 0, done: 0 }
  for (const task of tasks) counts[taskBucket(task.status)] += 1
  return counts
}
