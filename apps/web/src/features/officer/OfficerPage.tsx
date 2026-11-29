import { useQueries, useQuery } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link } from "react-router-dom"
import { useAuth } from "../../auth"
import { codeLabel, control, textValue } from "../../components/form"
import { DecisionLine, EmptyState, StatusLine, Surface } from "../../components/ui"
import type { CaseDetail, CitizenDecision, OfficerTask } from "../../domain"
import { api } from "../../services/api"
import { AnalyticsPanel } from "../analytics/AnalyticsPanel"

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

function taskClosed(status?: string | null) {
  return status === "COMPLETED" || status === "CANCELLED"
}

const ACTIVE_TASK_PREVIEW_COUNT = 9

export function OfficerHome() {
  const { t } = useTranslation()
  const role = useAuth((state) => state.principal?.role)
  const tasks = useQuery({ queryKey: ["officer-tasks", role], queryFn: () => api<OfficerTask[]>("/api/v1/officer/tasks") })

  const [status, setStatus] = useState("")
  const [expandedTasks, setExpandedTasks] = useState<Record<string, boolean>>({})
  const [activeRemainderOpen, setActiveRemainderOpen] = useState(false)
  const statuses = useMemo(() => [...new Set((tasks.data ?? []).map((task) => task.status))], [tasks.data])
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
  const visible = (tasks.data ?? []).filter((task) => !status || task.status === status)
  const activeTasks = status ? visible : visible.filter((task) => !taskClosed(task.status))
  const closedTasks = status ? [] : visible.filter((task) => taskClosed(task.status))
  const previewActiveTasks = activeTasks.slice(0, ACTIVE_TASK_PREVIEW_COUNT)
  const remainingActiveTasks = activeTasks.slice(ACTIVE_TASK_PREVIEW_COUNT)
  function taskCard(task: OfficerTask) {
    const detail = byCase.get(task.case_id)
    const decision = latestDecision.get(task.case_id)
    const suggestion = detail?.routing_snapshot?.candidates?.find((candidate) => candidate.agency === task.agency)
    const expanded = expandedTasks[task.id] === true
    return (
      <li key={task.id}><Surface className="grid h-full gap-3 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusLine code={task.status} officer />
        </div>
        <Link className="grid gap-1" to={`/officer/cases/${task.case_id}`}>
          <span className="serif text-2xl leading-tight">{task.action}</span>
          <span>{detail?.description}</span>
        </Link>
        <p className="text-muted">{[codeLabel(t, "category", detail?.issue?.category), detail?.issue?.location].filter(Boolean).join(" · ")}</p>
        <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={expanded} onToggle={(event) => setExpandedTasks((current) => ({ ...current, [task.id]: event.currentTarget.open }))}>
          <summary className="cursor-pointer font-semibold text-navy">{t("taskContext")}</summary>
          {expanded ? <div className="mt-3 grid gap-2">
            {task.agency ? <p>{task.agency}</p> : null}
            {suggestion ? <p className="rounded-2xl bg-white px-3 py-2 text-sm">{suggestion.reason}</p> : null}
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
      </Surface></li>
    )
  }
  return (
    <div className="grid gap-6">
      <section className="grid gap-3 rounded-civic-xl border border-line bg-white px-5 py-8 text-ink shadow-civic-lg sm:px-8">
        <p className="w-fit rounded-full bg-soft-accent px-4 py-2 text-sm font-semibold uppercase tracking-[0.14em] text-teal">{codeLabel(t, "role", role)}</p>
        <h1 className="serif text-4xl text-navy">{t("officerDesk")}</h1>
        <p className="max-w-2xl text-muted">{t("officerLead")}</p>
      </section>
      {tasks.isError ? <Surface className="p-5"><p role="alert" className="text-critical">{t("unavailable")}</p></Surface> : null}
      <Surface className="grid gap-3 p-4 sm:grid-cols-[1fr_auto] sm:items-center">
        <div>
          <h2 className="serif text-2xl">{t("tasks")}</h2>
          <p className="text-muted">{activeTasks.length} / {tasks.data?.length ?? 0}</p>
        </div>
        <label className="grid min-w-64 gap-1">{t("filterStatus")}
          <select className={control} value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">{t("allStatuses")}</option>
            {statuses.map((item) => <option key={item} value={item}>{textValue(t, item)}</option>)}
          </select>
        </label>
      </Surface>
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {previewActiveTasks.map(taskCard)}
      </ul>
      {remainingActiveTasks.length > 0 ? (
        <details className="rounded-civic-xl border border-line bg-white p-5 shadow-civic-md" open={activeRemainderOpen} onToggle={(event) => setActiveRemainderOpen(event.currentTarget.open)}>
          <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("moreActiveTasks")} ({remainingActiveTasks.length})</summary>
          {activeRemainderOpen ? <ul className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{remainingActiveTasks.map(taskCard)}</ul> : null}
        </details>
      ) : null}
      {activeTasks.length === 0 ? <EmptyState title={t("officerDesk")} message={t("noTasks")} /> : null}
      {closedTasks.length > 0 ? (
        <details className="rounded-civic-xl border border-line bg-white p-5 shadow-civic-md">
          <summary className="cursor-pointer text-2xl font-semibold text-navy">{textValue(t, "COMPLETED")} / {textValue(t, "CANCELLED")} ({closedTasks.length})</summary>
          <ul className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{closedTasks.map(taskCard)}</ul>
        </details>
      ) : null}
      <AnalyticsPanel />
    </div>
  )
}
