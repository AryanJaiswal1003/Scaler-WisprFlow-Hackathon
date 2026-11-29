import { useQueries, useQuery } from "@tanstack/react-query"
import { ArrowRight, Building2, CircleCheck, Hammer, Hourglass, MapPin, PlayCircle, TriangleAlert } from "lucide-react"
import { useMemo, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link } from "react-router-dom"
import { useAuth } from "../../auth"
import { cn } from "@/lib/utils"
import { FluidTabs } from "@/components/watermelon/fluid-tabs"
import { CategoryBadge, LoadingLine } from "../../components/civic"
import { codeLabel, textValue } from "../../components/form"
import { DecisionLine, Notice } from "../../components/ui"
import type { CaseDetail, CitizenDecision, OfficerTask } from "../../domain"
import { api } from "../../services/api"
import { AnalyticsPanel } from "../analytics/AnalyticsPanel"
import { countBuckets, TASK_BUCKETS, taskBucket, type TaskBucket } from "./queue"

function TaskOrder({ taskId, detail }: { taskId: string; detail?: CaseDetail }) {
  const { t } = useTranslation()
  const task = detail?.tasks.find((item) => item.id === taskId)
  const prerequisite = task?.depends_on ? detail?.tasks.find((item) => item.key === task.depends_on) : undefined
  const reason = detail?.routing_snapshot?.dependencies?.find((item) => item.task === task?.key)?.reason
  if (!prerequisite && !reason) return null
  return (
    <>
      {prerequisite ? <p>{t("afterTask")} {prerequisite.action}</p> : null}
      {reason ? <p>{t("providerReason")}: {reason}</p> : null}
    </>
  )
}

const PREVIEW_COUNT = 9
// GET /api/v1/officer/tasks returns at most this many jobs.
const QUEUE_LIMIT = 100

const BUCKET_STYLE: Record<TaskBucket, { pill: string; next: string; Icon: typeof Hammer }> = {
  ready: { pill: "bg-peach text-ember-dark", next: "bg-peach text-ember-dark", Icon: PlayCircle },
  working: { pill: "bg-sage text-forest", next: "bg-sage text-forest", Icon: Hammer },
  waiting: { pill: "bg-secondary text-muted", next: "bg-secondary text-ink", Icon: Hourglass },
  done: { pill: "bg-forest text-white", next: "bg-secondary text-forest", Icon: CircleCheck },
}

type Tab = "active" | TaskBucket

export function OfficerHome() {
  const { t } = useTranslation()
  const role = useAuth((state) => state.principal?.role)
  const tasks = useQuery({ queryKey: ["officer-tasks", role], queryFn: () => api<OfficerTask[]>("/api/v1/officer/tasks") })
  const [tab, setTab] = useState<Tab>("active")
  const [expandedTasks, setExpandedTasks] = useState<Record<string, boolean>>({})
  const [remainderOpen, setRemainderOpen] = useState(false)
  const caseIds = useMemo(() => [...new Set((tasks.data ?? []).map((task) => task.case_id))], [tasks.data])
  const cases = useQueries({
    queries: caseIds.map((caseId) => ({
      queryKey: ["case", caseId],
      queryFn: () => api<CaseDetail>(`/api/v1/cases/${caseId}`),
    })),
  })
  const byCase = new Map(cases.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))
  const decisions = useQueries({
    queries: caseIds.map((caseId) => ({
      queryKey: ["feedback", caseId],
      queryFn: () => api<CitizenDecision[]>(`/api/v1/cases/${caseId}/feedback`),
    })),
  })
  const latestDecision = new Map(caseIds.flatMap((caseId, index) => {
    const latest = decisions[index]?.data?.at(-1)
    return latest ? [[caseId, latest] as const] : []
  }))
  const all = tasks.data ?? []
  const counts = countBuckets(all)
  const activeCount = counts.ready + counts.working + counts.waiting
  const visible = all.filter((task) => tab === "active" ? taskBucket(task.status) !== "done" : taskBucket(task.status) === tab)
  const preview = visible.slice(0, PREVIEW_COUNT)
  const remainder = visible.slice(PREVIEW_COUNT)
  const tabs = [
    { id: "active", label: t("c_off_tab_active"), count: activeCount },
    ...TASK_BUCKETS.map((bucket) => ({ id: bucket, label: t(`c_off_bucket_${bucket}`), count: counts[bucket] })),
  ]

  function nextStep(task: OfficerTask, detail?: CaseDetail) {
    const bucket = taskBucket(task.status)
    if (bucket !== "waiting") return t(`c_off_next_${bucket}`)
    const own = detail?.tasks.find((item) => item.id === task.id)
    const before = own?.depends_on ? detail?.tasks.find((item) => item.key === own.depends_on) : undefined
    return before ? t("c_off_next_waiting", { task: before.action }) : t("c_off_next_waitingPlain")
  }

  function taskCard(task: OfficerTask) {
    const detail = byCase.get(task.case_id)
    const decision = latestDecision.get(task.case_id)
    const suggestion = detail?.routing_snapshot?.candidates?.find((candidate) => candidate.agency === task.agency)
    const expanded = expandedTasks[task.id] === true
    const bucket = taskBucket(task.status)
    const style = BUCKET_STYLE[bucket]
    const disputed = decision?.decision === "DISPUTED" || detail?.status === "DISPUTED"
    const href = `/officer/cases/${task.case_id}`
    return (
      <li key={task.id} className="min-w-0">
        <article className="civic-card grid h-full content-start gap-3 p-5">
          <div className="flex flex-wrap items-center gap-2">
            <CategoryBadge category={detail?.issue?.category} />
            <span className={cn("inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-sm font-semibold", style.pill)}>
              <style.Icon className="size-4" aria-hidden="true" />{textValue(t, task.status)}
            </span>
            {disputed ? <span className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-[#fdf0ee] px-3 text-sm font-semibold text-critical"><TriangleAlert className="size-4" aria-hidden="true" />{t("c_off_disputed")}</span> : null}
          </div>
          <h3 className="type-card break-words text-plum"><Link className="hover:underline" to={href}>{task.action}</Link></h3>
          {detail?.description ? <p className="line-clamp-3 break-words text-ink">{detail.description}</p> : null}
          <div className="grid gap-1 text-[0.95rem] text-muted">
            {detail?.issue?.location ? <p className="flex items-start gap-2"><MapPin className="mt-1 size-4 shrink-0" aria-hidden="true" /><span className="min-w-0 break-words">{detail.issue.location}</span></p> : null}
            {task.agency ? <p className="flex items-start gap-2"><Building2 className="mt-1 size-4 shrink-0" aria-hidden="true" /><span className="min-w-0 break-words">{task.agency}</span></p> : null}
          </div>
          <p className={cn("flex items-start gap-2 rounded-2xl px-4 py-3 font-semibold leading-snug", style.next)}>
            <style.Icon className="mt-0.5 size-5 shrink-0" aria-hidden="true" />{nextStep(task, detail)}
          </p>
          <Link to={href} className="inline-flex min-h-12 w-fit items-center gap-2 rounded-full bg-plum px-5 font-semibold text-white shadow-civic-sm hover:bg-plum-soft">
            {t("c_off_open")}<ArrowRight className="size-4" aria-hidden="true" />
          </Link>
          <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={expanded} onToggle={(event) => setExpandedTasks((current) => ({ ...current, [task.id]: event.currentTarget.open }))}>
            <summary className="cursor-pointer font-semibold text-muted">{t("taskContext")}</summary>
            {expanded ? <div className="mt-3 grid gap-2 text-sm">
              {suggestion ? <p className="rounded-2xl bg-surface px-3 py-2">{suggestion.reason}</p> : null}
              {detail?.issue && detail.issue.latitude != null && detail.issue.longitude != null ? <p>{[`${detail.issue.latitude}, ${detail.issue.longitude}`, codeLabel(t, "location", detail.issue.location_source), detail.issue.location_uncertainty_m == null ? "" : `${t("uncertainty")} ${detail.issue.location_uncertainty_m}`].filter(Boolean).join(" · ")}</p> : null}
              {detail?.issue && (detail.issue.latitude == null || detail.issue.longitude == null) ? <p>{t("noMapPoint")}</p> : null}
              {detail?.dimensions ? <p>{t("citizenVerification")}: {textValue(t, detail.dimensions.citizen_verification)}</p> : null}
              {detail?.dimensions ? <p>{t("escalationState")}: {textValue(t, detail.dimensions.escalation)}</p> : null}
              {typeof detail?.dimensions?.latest_check_cited === "boolean" ? <p>{t("latestCheckCited")}: {detail.dimensions.latest_check_cited ? t("yes") : t("no")}</p> : null}
              {detail?.dimensions ? <p>{t("evidenceState")}: {textValue(t, detail.dimensions.evidence_assessment)}</p> : null}
              {detail?.dimensions ? <p>{t("physicalResolution")}: {detail.dimensions.physical_resolution_established ? t("yes") : t("no")}</p> : null}
              <DecisionLine decision={decision} />
              <TaskOrder taskId={task.id} detail={detail} />
            </div> : null}
          </details>
        </article>
      </li>
    )
  }

  return (
    <div className="grid gap-6">
      <section className="dusk-deep grain grid gap-5 overflow-hidden rounded-[2rem] px-5 py-8 text-[#fff6ec] shadow-civic-lg sm:px-10 sm:py-10">
        <div className="flex flex-wrap items-center gap-2">
          <p className="type-eyebrow text-[#f8d9c2]">{t("c_off_eyebrow")}</p>
          <span className="rounded-full bg-white/15 px-3 py-1 text-sm font-semibold">{codeLabel(t, "role", role)}</span>
        </div>
        <h1 className="type-title">{t("officerDesk")}</h1>
        <p className="type-lead max-w-2xl text-[#fbe9da]">{t("c_off_lead")}</p>
        <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {TASK_BUCKETS.map((bucket) => {
            const Icon = BUCKET_STYLE[bucket].Icon
            return (
              <div key={bucket} className="grid gap-1 rounded-civic-lg bg-white/12 px-4 py-3 backdrop-blur-sm">
                <dt className="flex items-center gap-2 text-sm font-semibold text-[#fbe9da]"><Icon className="size-4 shrink-0" aria-hidden="true" />{t(`c_off_bucket_${bucket}`)}</dt>
                <dd className="tabular font-display text-4xl font-semibold leading-none">{tasks.isLoading ? "–" : `${counts[bucket]}${all.length >= QUEUE_LIMIT && counts[bucket] > 0 ? "+" : ""}`}</dd>
              </div>
            )
          })}
        </dl>
      </section>
      {tasks.isError ? <Notice>{t("unavailable")}</Notice> : null}
      <section className="grid gap-4" aria-labelledby="officer-tasks-title">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
          <h2 id="officer-tasks-title" className="type-section text-plum">{t("tasks")}</h2>
          <FluidTabs tabs={tabs} value={tab} onChange={(id) => { setTab(id as Tab); setRemainderOpen(false) }} label={t("tasks")} />
        </div>
        {all.length >= QUEUE_LIMIT ? <p className="rounded-2xl bg-secondary px-4 py-3 text-[0.95rem] text-ink">{t("c_off_capped", { count: QUEUE_LIMIT })}</p> : null}
        {tasks.isLoading ? <LoadingLine /> : null}
        {!tasks.isLoading && visible.length === 0 ? <p className="rounded-civic-lg border border-dashed border-line bg-surface px-5 py-8 text-center text-lg text-muted">{all.length === 0 ? t("noTasks") : t("c_off_noneHere")}</p> : null}
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3 [&>*]:min-w-0">{preview.map(taskCard)}</ul>
        {remainder.length > 0 ? (
          <details className="rounded-civic-xl border border-line bg-surface p-5 shadow-civic-sm" open={remainderOpen} onToggle={(event) => setRemainderOpen(event.currentTarget.open)}>
            <summary className="cursor-pointer text-xl font-semibold text-plum">{t("moreActiveTasks")} ({remainder.length})</summary>
            {remainderOpen ? <ul className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3 [&>*]:min-w-0">{remainder.map(taskCard)}</ul> : null}
          </details>
        ) : null}
      </section>
      <AnalyticsPanel />
    </div>
  )
}
