import { useQuery, useQueryClient } from "@tanstack/react-query"
import { lazy, Suspense, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useLocation, useParams } from "react-router-dom"
import { useAuth } from "../../auth"
import { SpeakOnce, When } from "../../components/civic"
import { useVoiceReplies } from "../report/voiceFirst"
import { codeLabel, control, eventLabel, textValue } from "../../components/form"
import { Button, CaptureList, DecisionLine, DimensionList, EmptyState, Field, Notice, PrivateImage, ResponsibilityList, RuleTrace, StatusLine, Surface } from "../../components/ui"
import type { Assessment, Capabilities, CaseDetail, CitizenDecision, DirectoryEntry, Escalation, EscalationSummary, EvidenceMeta, Related, Resolution, ResolutionChecks, ResolutionVersion, RoutingTask, TimelineEvent } from "../../domain"
import { ApiError, api, apiBlob, apiText } from "../../services/api"
import { rememberKey } from "../../services/keys"
import { useLiveEvents } from "../../services/live"
import { DependencyView } from "../graph/DependencyView"
import { LocationMap, PointPicker } from "../map/MapPage"
import { AssessmentView } from "../report/ReportPage"
import { CitizenSummary } from "./CitizenSummary"

// CopilotKit (and its markdown/diagram dependencies) only loads when the RTI agent is configured.
const RtiAgentPanel = lazy(() => import("../rti/RtiAgentPanel").then((module) => ({ default: module.RtiAgentPanel })))

function failure(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message || fallback : fallback
}

export function CasePage({ desk }: { desk: "citizen" | "officer" }) {
  const { caseId = "" } = useParams()
  const { t } = useTranslation()
  // Arriving straight from "Yes, send my complaint": say thank you like a person would.
  const justSent = Boolean((useLocation().state as { justSent?: boolean } | null)?.justSent)
  const [voiceOn] = useVoiceReplies()
  const queryClient = useQueryClient()
  const principal = useAuth((state) => state.principal)
  const [error, setError] = useState("")
  const [action, setAction] = useState("")
  const [response, setResponse] = useState("")
  const [outcome, setOutcome] = useState<"" | "OPEN" | "ADMINISTRATIVELY_CLOSED">("")
  const [cancelReason, setCancelReason] = useState("")
  const [agencyByTask, setAgencyByTask] = useState<Record<string, string>>({})
  const [agencyReasonByTask, setAgencyReasonByTask] = useState<Record<string, string>>({})
  const [selectedEvidence, setSelectedEvidence] = useState<string[]>([])
  const [dossierId, setDossierId] = useState<string | null>(null)
  const [routingExpanded, setRoutingExpanded] = useState(false)
  const [taskOrderExpanded, setTaskOrderExpanded] = useState(false)
  const [resolutionHistoryExpanded, setResolutionHistoryExpanded] = useState(false)
  const [timelineExpanded, setTimelineExpanded] = useState(false)
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const record = useQuery({ queryKey: ["case", caseId], queryFn: () => api<CaseDetail>(`/api/v1/cases/${caseId}`) })
  const timeline = useQuery({ queryKey: ["timeline", caseId], queryFn: () => api<TimelineEvent[]>(`/api/v1/cases/${caseId}/timeline`) })
  const resolution = useQuery({
    queryKey: ["resolution", caseId],
    queryFn: async () => {
      try { return await api<Resolution>(`/api/v1/cases/${caseId}/resolution`) }
      catch (caught) { if (caught instanceof ApiError && caught.status === 404) return null; throw caught }
    },
  })
  const history = useQuery({ queryKey: ["resolution-history", caseId], queryFn: () => api<ResolutionVersion[]>(`/api/v1/cases/${caseId}/resolution/history`) })
  const feedback = useQuery({ queryKey: ["feedback", caseId], queryFn: () => api<CitizenDecision[]>(`/api/v1/cases/${caseId}/feedback`) })
  const escalations = useQuery({ queryKey: ["escalations", caseId], enabled: desk === "citizen", queryFn: () => api<EscalationSummary[]>(`/api/v1/cases/${caseId}/escalations`) })
  const activeDossier = dossierId ?? escalations.data?.[0]?.id ?? null
  const dossier = useQuery({ queryKey: ["dossier", activeDossier], enabled: Boolean(activeDossier), queryFn: () => api<Escalation>(`/api/v1/escalations/${activeDossier}`) })
  const directory = useQuery({ queryKey: ["directory"], enabled: principal?.role === "admin" && desk === "officer", queryFn: () => api<DirectoryEntry[]>("/api/v1/officer/directory") })
  const [content, setContent] = useState<string | null>(null)
  const data = record.data
  async function reload() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["case", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["timeline", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["resolution", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["resolution-history", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["feedback", caseId] }),
      queryClient.invalidateQueries({ queryKey: ["escalations", caseId] }),
    ])
  }
  useLiveEvents(record.isSuccess && capabilities.data?.events.sse ? `/api/v1/cases/${caseId}/events/stream` : null, (name) => {
    if (name === "case.activity") void reload()
  })
  async function completeTask(taskId: string) {
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/complete`, { method: "POST", body: JSON.stringify({ note: action }) })
      setAction("")
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function acknowledgeTask(taskId: string) {
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/acknowledge`, { method: "POST" })
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function reopenTask(taskId: string) {
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/reopen`, { method: "POST", body: JSON.stringify({ reason: action }) })
      setAction("")
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function correctAgency(taskId: string) {
    const agency = (agencyByTask[taskId] ?? "").trim()
    const reason = (agencyReasonByTask[taskId] ?? "").trim()
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/agency`, { method: "POST", body: JSON.stringify({ agency, reason }) })
      setAgencyByTask((current) => ({ ...current, [taskId]: "" }))
      setAgencyReasonByTask((current) => ({ ...current, [taskId]: "" }))
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function recordResponse() {
    setError("")
    try {
      await api(`/api/v1/cases/${caseId}/official-responses`, {
        method: "POST",
        body: JSON.stringify({
          text: response,
          evidence_ids: selectedEvidence,
          ...(outcome ? { administrative_outcome: outcome } : {}),
        }),
      })
      setResponse("")
      setOutcome("")
      setSelectedEvidence([])
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function cancelComplaint() {
    setError("")
    try {
      await api(`/api/v1/cases/${caseId}/cancellation`, { method: "POST", body: JSON.stringify({ reason: cancelReason }) })
      setCancelReason("")
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function taskAction(taskId: string, complete: boolean) {
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/actions`, { method: "POST", body: JSON.stringify({ action, complete }) })
      setAction("")
      await reload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  if (!data) return <p>{record.isError ? t("unavailable") : t("loading")}</p>
  const back = desk === "citizen" ? "/app" : "/officer"
  const latestDecision = feedback.data?.at(-1)
  const openTasks = data.tasks.filter((task) => task.status && task.status !== "COMPLETED" && task.status !== "CANCELLED")
  const placeLabel = [
    data.issue?.location || data.description,
    textValue(t, data.status),
    data.dimensions ? `${t("physicalResolution")}: ${data.dimensions.physical_resolution_established ? t("yes") : t("no")}` : "",
    typeof data.dimensions?.latest_check_cited === "boolean" ? `${t("latestCheckCited")}: ${data.dimensions.latest_check_cited ? t("yes") : t("no")}` : "",
    latestDecision ? `${t("recordedDecisions")}: ${t("version")} ${latestDecision.assessment_version} · ${textValue(t, latestDecision.decision)} — ${latestDecision.comment}` : "",
    `${t("unresolvedTasks")}: ${openTasks.length === 0 ? t("no") : openTasks.map((task) => [task.action, task.agency].filter(Boolean).join(" · ")).join(" ")}`,
  ].filter(Boolean).join(" ")
  const citizen = desk === "citizen"
  const escalating = data.status === "DISPUTED" || data.status === "ESCALATION_DRAFTED"
  const fullRecord = (
    <>
      {citizen ? null : <p><Link to={back}>{t("back")}</Link></p>}
      <Surface className="grid gap-4 p-5 sm:p-6">
        <header>
          {citizen ? <h2 className="type-section break-words text-plum">{t("caseStatus")}</h2> : <h1 className="serif break-words text-4xl text-navy">{data.description}</h1>}
          <p className="mt-2"><StatusLine code={data.status} officer={desk === "officer"} /> · {data.external_submission ? "" : t("notSent")}</p>
          <p className="mt-3 max-w-2xl text-muted">{t("closedAdmin")}</p>
        </header>
        <DimensionList dimensions={data.dimensions} officer={desk === "officer"} />
      </Surface>
      {data.issue ? (
        <Surface className="grid gap-2 p-5 sm:p-6">
          <h2 className="serif text-3xl">{t("location")}</h2>
          <p>{codeLabel(t, "category", data.issue.category)}</p>
          <p>{data.issue.location}</p>
          {data.issue.latitude != null && data.issue.longitude != null ? (
            <>
              <p>{[`${data.issue.latitude}, ${data.issue.longitude}`, codeLabel(t, "location", data.issue.location_source), data.issue.location_uncertainty_m == null ? "" : `${t("uncertainty")} ${data.issue.location_uncertainty_m}`].filter(Boolean).join(" · ")}</p>
              <LocationMap latitude={data.issue.latitude} longitude={data.issue.longitude} label={placeLabel} />
            </>
          ) : desk === "citizen" ? (
            <CaseMapPoint caseId={caseId} sources={capabilities.data?.intake.location_sources ?? []} onSaved={reload} />
          ) : <p>{t("noMapPoint")}</p>}
        </Surface>
      ) : null}
      {desk === "citizen" && data.draft_id ? <NearbyReports draftId={data.draft_id} issueId={data.issue?.id} hasPoint={data.issue?.latitude != null} /> : null}
      {data.routing_snapshot ? (
        <details className="min-w-0 overflow-x-clip rounded-civic-xl border border-line bg-white p-5 shadow-civic-md sm:p-6" open={routingExpanded} onToggle={(event) => setRoutingExpanded(event.currentTarget.open)}>
          <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("routingTitle")}</summary>
          {routingExpanded ? (
            <div className="mt-4 grid gap-2">
              <ResponsibilityList routing={data.routing_snapshot} />
              <RuleTrace routing={data.routing_snapshot} />
            </div>
          ) : null}
        </details>
      ) : null}
      <details data-testid="case-dependencies" className="min-w-0 overflow-x-clip rounded-civic-xl border border-line bg-white p-5 shadow-civic-md sm:p-6" open={taskOrderExpanded} onToggle={(event) => setTaskOrderExpanded(event.currentTarget.open)}>
        <summary data-testid="case-dependencies-summary" className="cursor-pointer text-2xl font-semibold text-navy">{t("dependencies")} ({data.tasks.length})</summary>
        {taskOrderExpanded ? <div className="mt-4"><DependencyView tasks={data.tasks} reasons={data.routing_snapshot?.dependencies} /></div> : null}
      </details>
      {desk === "officer" && principal?.role === "admin" ? (
        <section className="grid gap-3">
          <h2 className="serif text-3xl">{t("assignOfficer")}</h2>
          {data.tasks.map((task) => <AssignRow key={task.id} taskId={task.id ?? ""} label={[task.action, task.agency].filter(Boolean).join(" · ")} officers={directory.data ?? []} onDone={reload} />)}
        </section>
      ) : null}
      {desk === "officer" ? (
        <Surface className="grid gap-3 p-5 sm:p-6">
          <h2 className="serif text-3xl">{t("recordAction")}</h2>
          {feedback.data?.at(-1) ? <p>{t("recordedDecisions")}: {t("version")} {feedback.data.at(-1)?.assessment_version} · <StatusLine code={feedback.data.at(-1)?.decision} /> — {feedback.data.at(-1)?.comment}</p> : null}
          <Field label={t("actionText")}><textarea className={`${control} min-h-24 py-2`} value={action} onChange={(event) => setAction(event.target.value)} /></Field>
          {data.tasks.filter((task) => {
            if (!principal) return false
            if (principal.role === "admin") return true
            if (task.assigned_to === principal.id) return true
            return principal.role === "officer" && Boolean(principal.is_demo) && !task.assigned_to
          }).map((task) => {
            const caseClosed = data.dimensions?.lifecycle === "CLOSED" || data.dimensions?.lifecycle === "CANCELLED" || data.status === "CANCELLED" || data.status === "RESOLVED"
            const taskClosed = task.status === "COMPLETED" || task.status === "CANCELLED" || task.status === "BLOCKED_BY_DEPENDENCY" || caseClosed
            const canAcknowledge = task.status === "READY" && !caseClosed
            const canReopen = task.status === "COMPLETED" && data.dimensions?.lifecycle !== "CANCELLED" && data.status !== "CANCELLED"
            const agencyValue = agencyByTask[task.id ?? ""] ?? ""
            const agencyReason = agencyReasonByTask[task.id ?? ""] ?? ""
            return (
            <div key={task.id} className="grid gap-3 border border-line p-3">
              <p className="w-full">{task.action} · <StatusLine code={task.status} />{task.agency ? ` · ${task.agency}` : ""}</p>
              <div className="flex flex-wrap gap-2">
                {canAcknowledge ? <Button type="button" tone="quiet" onClick={() => void acknowledgeTask(task.id ?? "")}>{t("acknowledgeTask")}</Button> : null}
                {!taskClosed ? <Button type="button" tone="quiet" disabled={!action.trim()} onClick={() => void taskAction(task.id ?? "", false)}>{t("recordAction")}</Button> : null}
                {!taskClosed ? <Button type="button" disabled={!action.trim()} onClick={() => void completeTask(task.id ?? "")}>{t("markComplete")}</Button> : null}
                {canReopen ? <Button type="button" tone="quiet" disabled={!action.trim()} onClick={() => void reopenTask(task.id ?? "")}>{t("reopenTask")}</Button> : null}
              </div>
              {!taskClosed ? (
                <div className="grid gap-2">
                  <h3 className="serif text-xl">{t("correctAgency")}</h3>
                  <p className="text-muted">{t("agencyUnverified")}</p>
                  <Field label={t("agencyLabel")}><input className={control} value={agencyValue} onChange={(event) => setAgencyByTask((current) => ({ ...current, [task.id ?? ""]: event.target.value }))} /></Field>
                  <Field label={t("agencyReason")}><textarea className={`${control} min-h-20 py-2`} value={agencyReason} onChange={(event) => setAgencyReasonByTask((current) => ({ ...current, [task.id ?? ""]: event.target.value }))} /></Field>
                  <Button type="button" tone="quiet" disabled={!agencyValue.trim() || !agencyReason.trim()} onClick={() => void correctAgency(task.id ?? "")}>{t("saveAgency")}</Button>
                </div>
              ) : null}
              <TaskPhoto taskId={task.id ?? ""} onDone={reload} />
            </div>
            )
          })}
          <h2 className="serif text-3xl">{t("recordResponse")}</h2>
          <Field label={t("responseText")}><textarea className={`${control} min-h-24 py-2`} value={response} onChange={(event) => setResponse(event.target.value)} /></Field>
          <Field label={t("administrativeOutcome")}>
            <select className={control} value={outcome} onChange={(event) => setOutcome(event.target.value as "" | "OPEN" | "ADMINISTRATIVELY_CLOSED")}>
              <option value="">{t("outcomeRecordOnly")}</option>
              <option value="OPEN">{t("outcomeKeepOpen")}</option>
              <option value="ADMINISTRATIVELY_CLOSED">{t("outcomeAdminClosed")}</option>
            </select>
          </Field>
          {outcome === "ADMINISTRATIVELY_CLOSED" ? <p className="text-muted">{t("adminClosedNote")}</p> : null}
          <fieldset>
            <legend>{t("includeEvidence")}</legend>
            {(data.work_evidence ?? []).map((item) => (
              <label key={item.id} className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={selectedEvidence.includes(item.id)} onChange={(event) => setSelectedEvidence(event.target.checked ? [...selectedEvidence, item.id] : selectedEvidence.filter((id) => id !== item.id))} />{workCaption(data.tasks, item)}</label>
            ))}
          </fieldset>
          <Button type="button" disabled={!response.trim() || data.status === "RESOLVED" || data.status === "CANCELLED"} onClick={() => void recordResponse()}>{t("recordResponse")}</Button>
        </Surface>
      ) : null}
      {desk === "citizen" && data.status !== "CANCELLED" && data.status !== "RESOLVED" && data.dimensions?.lifecycle !== "CLOSED" && data.dimensions?.lifecycle !== "CANCELLED" ? (
        <Surface className="grid gap-3 p-5 sm:p-6">
          <h2 className="serif text-3xl">{t("cancelComplaint")}</h2>
          <Field label={t("cancelReason")}><textarea className={`${control} min-h-24 py-2`} value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} /></Field>
          <Button type="button" tone="quiet" disabled={!cancelReason.trim()} onClick={() => void cancelComplaint()}>{t("confirmCancel")}</Button>
        </Surface>
      ) : null}
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-3xl">{t("evidenceTitle")}</h2>
        {(data.evidence_ids ?? []).map((evidenceId) => <CitizenEvidence key={evidenceId} evidenceId={evidenceId} alt={data.description} />)}
        {(data.work_evidence ?? []).map((item) => <WorkFigure key={item.id} item={item} tasks={data.tasks} />)}
      </Surface>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-3xl">{t("resolutionTitle")}</h2>
        {resolution.data ? (
          <div className="grid gap-3 bg-white p-4">
            <h3 className="serif text-2xl">{t("officialResponse")}</h3>
            <blockquote className="border-l-4 border-navy pl-3">{resolution.data.official_response}</blockquote>
            <p>{t("keepOriginal")}</p>
            <h3 className="serif text-2xl">{t("assessment")}</h3>
            <p><StatusLine code={resolution.data.outcome} officer={desk === "officer"} /></p>
            <p>{resolution.data.explanation}</p>
            <CheckSummary checks={resolution.data.checks_at_assessment} tasks={data.tasks} work={data.work_evidence ?? []} citizenEvidence={data.evidence_ids ?? []} events={timeline.data ?? []} />
            {(resolution.data.evidence_ids ?? []).map((id) => {
              const work = data.work_evidence?.find((item) => item.id === id)
              if (work) return <WorkFigure key={id} item={work} tasks={data.tasks} />
              if (data.evidence_ids?.includes(id)) return <CitizenEvidence key={id} evidenceId={id} alt={data.description} />
              return <p key={id}>{id}</p>
            })}
            <p>{t("version")} {resolution.data.version}</p>
            <SnapshotTrace rulesVersion={resolution.data.rules_version} sourceHash={resolution.data.source_hash} />
            <DimensionList dimensions={resolution.data.dimensions} officer={desk === "officer"} />
          </div>
        ) : resolution.isError ? <p>{t("unavailable")}</p> : resolution.isPending ? <p>{t("loading")}</p> : <p>{t("noResolution")}</p>}
        <h3 className="serif text-2xl">{t("recordedDecisions")}</h3>
        <ol className="grid gap-3">{(feedback.data ?? []).map((item) => <li key={item.id}><When value={item.created_at} /><p>{t("version")} {item.assessment_version}: <StatusLine code={item.decision} /></p><p>{item.comment}</p></li>)}</ol>
        {feedback.data?.length === 0 ? <p>{t("noDecisions")}</p> : null}
        <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={resolutionHistoryExpanded} onToggle={(event) => setResolutionHistoryExpanded(event.currentTarget.open)}>
          <summary className="cursor-pointer font-semibold text-navy">{t("history")} ({history.data?.length ?? 0})</summary>
          {resolutionHistoryExpanded ? <ol className="mt-3 grid gap-3">{(history.data ?? []).map((item) => {
            const reviewed = (feedback.data ?? []).filter((decision) => decision.assessment_id === item.id)
            return (
              <li key={item.id} className="grid gap-1 border border-line bg-white px-3 py-2">
                <p>{t("version")} {item.version}: <StatusLine code={item.outcome} officer={desk === "officer"} /></p>
                {item.official_response ? <blockquote className="border-l-4 border-navy pl-3">{item.official_response}</blockquote> : null}
                <When value={item.created_at} />
                <SnapshotTrace rulesVersion={item.rules_version} sourceHash={item.source_hash} />
                <p>{item.explanation}</p>
                {item.checks ? <CheckSummary checks={item.checks} tasks={data.tasks} work={data.work_evidence ?? []} citizenEvidence={data.evidence_ids ?? []} events={timeline.data ?? []} /> : null}
                {reviewed.map((decision) => <DecisionLine key={decision.id} decision={decision} />)}
              </li>
            )
          })}</ol> : null}
        </details>
      </Surface>
      {desk === "citizen" ? (
        <>
          {capabilities.data?.rti?.available && capabilities.data.rti.agui?.available ? <Suspense fallback={null}><RtiAgentPanel caseId={caseId} canFile={data.status === "DISPUTED" || data.status === "ESCALATION_DRAFTED"} portal={capabilities.data.rti} onDone={reload} /></Suspense> : null}
          <EscalationPanel caseId={caseId} canCreate={data.status === "DISPUTED"} tasks={data.tasks} reasons={data.routing_snapshot?.dependencies} dimensions={data.dimensions} decision={feedback.data?.at(-1)} dossier={dossier.data} history={history.isSuccess ? history.data ?? [] : null} names={sourceNames(t, data, history.data ?? [], timeline.data ?? [])} events={timeline.data ?? []} onCreated={(id) => { setDossierId(id); setContent(null) }} onReload={async () => { await reload(); if (activeDossier) await queryClient.invalidateQueries({ queryKey: ["dossier", activeDossier] }) }} content={content ?? dossier.data?.content ?? ""} setContent={setContent} />
        </>
      ) : null}
      {(timeline.data ?? []).length === 0 ? <EmptyState title={t("timeline")} message={t("noTimeline")} /> : (
        <details className="min-w-0 overflow-x-clip rounded-civic-xl border border-line bg-white p-5 shadow-civic-md sm:p-6" open={timelineExpanded} onToggle={(event) => setTimelineExpanded(event.currentTarget.open)}>
          <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("timeline")} ({timeline.data?.length ?? 0})</summary>
          {timelineExpanded ? <ol className="mt-3">{(timeline.data ?? []).map((item, index) => <TimelineEntry key={`${item.created_at}-${index}`} item={item} tasks={data.tasks} work={data.work_evidence ?? []} officer={desk === "officer"} />)}</ol> : null}
        </details>
      )}
    </>
  )
  if (!citizen) return <div className="grid min-w-0 gap-8">{fullRecord}<Notice>{error}</Notice></div>
  return (
    <div className="grid min-w-0 gap-8">
      {justSent ? (
        <section className="dusk-deep grain grid gap-1 rounded-civic-xl p-5 text-white shadow-civic-md" role="status" aria-labelledby="thanks-title">
          <SpeakOnce text={`${t("c_thanksSentTitle")}. ${t("c_thanksSent")}`} turnKey={caseId} enabled={voiceOn} />
          <h2 id="thanks-title" className="type-card">{t("c_thanksSentTitle")}</h2>
          <p className="text-[1.0625rem] leading-relaxed text-white/90">{t("c_thanksSent")}</p>
        </section>
      ) : null}
      <CitizenSummary data={data} resolution={resolution.data} onDecided={reload} />
      <details data-testid="case-full-record" className="group min-w-0 rounded-civic-xl border border-line bg-surface/60 p-4 sm:p-5" open={escalating || undefined}>
        <summary data-testid="case-full-record-summary" className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 font-semibold text-ink marker:content-none [&::-webkit-details-marker]:hidden">
          <span className="type-card text-plum">{t("c_fullRecord")}</span>
          <span className="rounded-full bg-secondary px-3 py-1 text-sm text-muted group-open:hidden">+</span>
        </summary>
        <div className="mt-5 grid min-w-0 gap-8">{fullRecord}</div>
      </details>
      <Notice>{error}</Notice>
    </div>
  )
}

function CaseMapPoint({ caseId, sources, onSaved }: { caseId: string; sources: string[]; onSaved: () => Promise<void> }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const id = useAuth((state) => state.principal?.id)
  const [latitude, setLatitude] = useState<number | null>(null)
  const [longitude, setLongitude] = useState<number | null>(null)
  const [source, setSource] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const ready = latitude != null && longitude != null && Boolean(source)
  async function save() {
    if (!ready || saving) return
    setError("")
    setSaving(true)
    try {
      await api(`/api/v1/cases/${caseId}/map-point`, { method: "POST", body: JSON.stringify({ latitude, longitude, location_source: source }) })
      await onSaved()
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["cases", id] }),
        queryClient.invalidateQueries({ queryKey: ["timeline", caseId] }),
      ])
    } catch (caught) {
      setError(failure(caught, t("conflict")))
    } finally {
      setSaving(false)
    }
  }
  return (
    <div className="grid gap-3">
      <p>{t("noMapPoint")}</p>
      <p className="text-muted">{t("chooseOnMap")}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("latitude")}><input className={control} inputMode="decimal" value={latitude == null ? "" : String(latitude)} onChange={(event) => {
          const text = event.target.value.trim()
          if (text === "") setLatitude(null)
          else {
            const value = Number(text)
            if (Number.isFinite(value)) setLatitude(value)
          }
        }} /></Field>
        <Field label={t("longitude")}><input className={control} inputMode="decimal" value={longitude == null ? "" : String(longitude)} onChange={(event) => {
          const text = event.target.value.trim()
          if (text === "") setLongitude(null)
          else {
            const value = Number(text)
            if (Number.isFinite(value)) setLongitude(value)
          }
        }} /></Field>
      </div>
      <PointPicker latitude={latitude} longitude={longitude} onPick={(lat, lon) => {
        setLatitude(lat)
        setLongitude(lon)
        if (!source && sources.includes("user_selected")) setSource("user_selected")
      }} />
      <Field label={t("locationSource")}>
        <select className={control} value={source} onChange={(event) => setSource(event.target.value)}>
          <option value="" />
          {sources.map((item) => <option key={item} value={item}>{codeLabel(t, "location", item)}</option>)}
        </select>
      </Field>
      {(sources.includes("gps")) ? (
        <Button type="button" tone="quiet" onClick={() => {
          if (!navigator.geolocation) { setError(t("locationDenied")); return }
          navigator.geolocation.getCurrentPosition((position) => {
            setLatitude(position.coords.latitude)
            setLongitude(position.coords.longitude)
            setSource("gps")
          }, () => setError(t("locationDenied")))
        }}>{t("useMyLocation")}</Button>
      ) : null}
      <Button type="button" disabled={!ready || saving} onClick={() => void save()}>{t("saveMapPoint")}</Button>
      <Notice>{error}</Notice>
    </div>
  )
}

function AssignRow({ taskId, label, officers, onDone }: { taskId: string; label: string; officers: DirectoryEntry[]; onDone: () => Promise<void> }) {
  const { t } = useTranslation()
  const [picked, setPicked] = useState("")
  const officerId = officers.some((officer) => officer.id === picked) ? picked : officers[0]?.id ?? ""
  return (
    <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); if (!officerId) return; void api(`/api/v1/tasks/${taskId}/assign`, { method: "POST", body: JSON.stringify({ officer_id: officerId }) }).then(onDone) }}>
      <Field label={label}><select className={control} value={officerId} onChange={(event) => setPicked(event.target.value)}>{officers.map((officer) => <option key={officer.id} value={officer.id}>{officer.email}</option>)}</select></Field>
      <Button type="submit" disabled={!officerId}>{t("assign")}</Button>
    </form>
  )
}

function SnapshotTrace({ rulesVersion, sourceHash }: { rulesVersion?: string | null; sourceHash?: string | null }) {
  const { t } = useTranslation()
  if (!rulesVersion && !sourceHash) return null
  return (
    <>
      {rulesVersion ? <p>{t("field_rules_version")}: {rulesVersion}</p> : null}
      {sourceHash ? <p className="break-all">{t("field_source_hash")}: {sourceHash}</p> : null}
    </>
  )
}

function CheckSummary({ checks, tasks, work, citizenEvidence, events }: { checks: ResolutionChecks; tasks: RoutingTask[]; work: { id: string; task_id: string; description: string; width?: number; height?: number }[]; citizenEvidence: string[]; events: TimelineEvent[] }) {
  const { t } = useTranslation()
  const cited = new Set(checks.evidence_ids ?? [])
  const uncited = (checks.work_evidence_ids ?? []).filter((id) => !cited.has(id))
  return (
    <div className="grid gap-1">
      <p>{t("physicalResolution")}: {checks.physical_resolution_established ? t("yes") : t("no")}</p>
      <p>{t("evidenceAttached")}: {checks.evidence_attached ? t("yes") : t("no")}</p>
      <p>{t("workRecorded")}: {checks.work_action_recorded ? t("yes") : t("no")}</p>
      <p>{t("unresolvedTasks")}: {namedTasks(tasks, checks.incomplete_task_ids) || t("no")}</p>
      <p>{t("blockedTasks")}: {namedTasks(tasks, checks.blocked_task_ids) || t("no")}</p>
      {(checks.evidence_ids ?? []).length > 0 ? <ul>{(checks.evidence_ids ?? []).map((id) => <li key={id}>{evidenceName(t, id, tasks, work, citizenEvidence)}</li>)}</ul> : null}
      {uncited.length > 0 ? <div><p>{t("source_task_evidence_ids")}</p><ul>{uncited.map((id) => <li key={id}>{evidenceName(t, id, tasks, work, citizenEvidence)}</li>)}</ul></div> : null}
      {(checks.work_event_ids ?? []).length > 0 ? <ul>{(checks.work_event_ids ?? []).map((id) => {
        const event = events.find((item) => item.id === id)
        return <li key={id}>{event ? eventCaption(t, event, tasks, work) : id}</li>
      })}</ul> : null}
    </div>
  )
}

function namedTasks(tasks: RoutingTask[], ids: string[] | undefined) {
  return (ids ?? []).map((id) => tasks.find((task) => task.id === id)?.action ?? id).join(", ")
}

function TimelineEntry({ item, tasks, work, officer }: { item: TimelineEvent; tasks: RoutingTask[]; work: { id: string; task_id: string; description: string; width?: number; height?: number }[]; officer: boolean }) {
  const { t } = useTranslation()
  const assigned = item.kind === "task.assigned" ? tasks.filter((task) => task.id && task.id === item.subject_id) : []
  const acted = item.kind === "task.action" ? tasks.filter((task) => task.id && task.id === item.subject_id) : []
  const photos = item.kind === "task.evidence_added" ? work.filter((photo) => photo.id === item.subject_id) : []
  const prepared = item.kind === "escalation.export_prepared"
  const label = eventLabel(t, item.kind, officer)
  const replies = [
    ...assigned.map((task) => task.action),
    ...acted.map((task) => task.action),
    ...photos.map((photo) => workCaption(tasks, photo)),
  ]
  return (
    <li className="border-b border-line px-4 py-4 last:border-b-0 sm:px-5">
      <div className="flex min-w-0 gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#f3f4f6] text-sm font-semibold" aria-hidden="true">{label.slice(0, 1)}</span>
        <div className="min-w-0 flex-1">
          <p className="text-sm"><span className="font-semibold">{label}</span> <span className="text-muted">· <When value={item.created_at} /></span></p>
          {assigned.length > 0 || photos.length > 0 ? null : <p className="mt-2">{prepared ? t("sentFalse") : item.detail}</p>}
          {replies.length > 0 ? (
            <ul className="mt-3 grid gap-2 border-l-2 border-line pl-3">
              {replies.map((reply, index) => <li key={`${reply}-${index}`} className="rounded-2xl bg-[#f6f7f9] px-3 py-2">{reply}</li>)}
            </ul>
          ) : null}
        </div>
      </div>
    </li>
  )
}

function workCaption(tasks: RoutingTask[], item: { task_id: string; description: string }) {
  const task = tasks.find((entry) => entry.id === item.task_id)
  return [task?.action, item.description].filter(Boolean).join(" — ")
}

function sizedWork(t: (key: string) => string, tasks: RoutingTask[], item: { task_id: string; description: string; width?: number; height?: number }) {
  const size = item.width != null && item.height != null ? `${t("width")} ${item.width} · ${t("height")} ${item.height}` : ""
  return [workCaption(tasks, item), size].filter(Boolean).join(" · ")
}

function evidenceName(t: (key: string) => string, id: string, tasks: RoutingTask[], work: { id: string; task_id: string; description: string; width?: number; height?: number }[], citizenEvidence: string[]) {
  const photo = work.find((item) => item.id === id)
  if (photo) return sizedWork(t, tasks, photo)
  return citizenEvidence.includes(id) ? t("citizenPhotograph") : id
}

function taskForEvent(tasks: RoutingTask[], event: TimelineEvent, work: { id: string; task_id: string }[]) {
  const linked = event.subject_id ? tasks.find((task) => task.id === event.subject_id) : undefined
  if (linked) return linked
  const photo = work.find((item) => item.id === event.subject_id)
  return photo ? tasks.find((task) => task.id === photo.task_id) : undefined
}

function eventCaption(t: (key: string, options?: { defaultValue?: string }) => string, event: TimelineEvent, tasks: RoutingTask[], work: { id: string; task_id: string }[]) {
  const task = taskForEvent(tasks, event, work)
  const kind = codeLabel(t, "event", event.kind)
  return task ? `${kind} — ${task.action}` : kind
}

function WorkFigure({ item, tasks }: { item: { id: string; task_id: string; description: string; width?: number; height?: number }; tasks: RoutingTask[] }) {
  const { t } = useTranslation()
  const caption = workCaption(tasks, item)
  return (
    <figure>
      <PrivateImage path={`/api/v1/task-evidence/${item.id}/content`} alt={caption} />
      <figcaption>{caption}</figcaption>
      {item.width != null && item.height != null ? <p>{t("width")} {item.width} · {t("height")} {item.height}</p> : null}
    </figure>
  )
}

function CitizenEvidence({ evidenceId, alt }: { evidenceId: string; alt: string }) {
  const { t } = useTranslation()
  const meta = useQuery({ queryKey: ["evidence", evidenceId], queryFn: () => api<EvidenceMeta>(`/api/v1/evidence/${evidenceId}`) })
  const assessment = useQuery({
    queryKey: ["evidence-assessment", evidenceId],
    queryFn: async () => {
      try { return await api<Assessment>(`/api/v1/evidence/${evidenceId}/assessment`) }
      catch (caught) { if (caught instanceof ApiError && caught.status === 404) return null; throw caught }
    },
  })
  const mediaType = meta.data?.media_type ?? ""
  const isImage = mediaType.startsWith("image/")
  const isVideo = mediaType.startsWith("video/")
  return (
    <article className="grid gap-2 border border-line bg-white p-3">
      {isImage ? <PrivateImage path={`/api/v1/evidence/${evidenceId}/content`} alt={alt || t("citizenPhotograph")} /> : null}
      {!isImage ? <PrivateEvidenceFile path={`/api/v1/evidence/${evidenceId}/content`} video={isVideo} /> : null}
      {meta.data ? <p>{[mediaType, meta.data.width > 0 && meta.data.height > 0 ? `${t("width")} ${meta.data.width} · ${t("height")} ${meta.data.height}` : ""].filter(Boolean).join(" · ")}</p> : null}
      <CaptureList capture={meta.data?.capture} />
      {assessment.data ? <AssessmentView assessment={assessment.data} /> : null}
      {assessment.data === null ? <p>{t("noAssessment")}</p> : null}
    </article>
  )
}

function PrivateEvidenceFile({ path, video }: { path: string; video: boolean }) {
  const { t } = useTranslation()
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let objectUrl = ""
    let active = true
    apiBlob(path).then((blob) => {
      objectUrl = URL.createObjectURL(blob)
      if (active) setUrl(objectUrl)
    }).catch(() => undefined)
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [path])
  if (!url) return <p>{t("loading")}</p>
  if (video) return <video src={url} controls className="max-h-80 w-full" />
  return <a className="underline" href={url} target="_blank" rel="noreferrer">{t("openEvidence")}</a>
}

function TaskPhoto({ taskId, onDone }: { taskId: string; onDone: () => Promise<void> }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [file, setFile] = useState<File | null>(null)
  const [description, setDescription] = useState("")
  const [error, setError] = useState("")
  const imageMediaTypes = capabilities.data?.evidence.media_types.filter((type) => type.startsWith("image/")) ?? []
  async function upload() {
    if (!file || !description.trim()) return
    const limits = capabilities.data?.evidence
    if (limits && file.size > limits.max_bytes) { setError(t("fileTooLarge")); return }
    if (file.type && !imageMediaTypes.includes(file.type)) { setError(t("wrongType")); return }
    const body = new FormData()
    body.set("description", description)
    body.set("file", file)
    setError("")
    try {
      await api(`/api/v1/tasks/${taskId}/evidence`, { method: "POST", body })
      setDescription("")
      setFile(null)
      await onDone()
    } catch (caught) {
      setError(failure(caught, t("uploadFailed")))
    }
  }
  return (
    <div className="grid w-full gap-2">
      <Field label={t("photoDescription")}><input className={control} value={description} onChange={(event) => setDescription(event.target.value)} /></Field>
      <input type="file" aria-label={t("attachTaskPhoto")} accept={imageMediaTypes.join(",")} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      <Button type="button" tone="quiet" disabled={!file || !description.trim()} onClick={() => void upload()}>{t("attachTaskPhoto")}</Button>
      <Notice>{error}</Notice>
    </div>
  )
}

function NearbyReports({ draftId, issueId, hasPoint }: { draftId: string; issueId?: string; hasPoint: boolean }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [statements, setStatements] = useState<Record<string, string>>({})
  const [message, setMessage] = useState("")
  const [expanded, setExpanded] = useState(false)
  const related = useQuery({
    queryKey: ["related", draftId],
    enabled: hasPoint,
    queryFn: () => api<Related>(`/api/v1/complaint-drafts/${draftId}/related-issues`),
  })
  const candidates = (related.data?.candidates ?? []).filter((item) => item.issue_id !== issueId)
  async function confirm(targetIssueId: string) {
    if (!issueId) return
    const statement = (statements[targetIssueId] ?? "").trim()
    if (!statement) return
    setMessage("")
    try {
      await api(`/api/v1/issues/${issueId}/links`, { method: "POST", body: JSON.stringify({ target_issue_id: targetIssueId, statement }) })
      setStatements((current) => ({ ...current, [targetIssueId]: "" }))
      setMessage(t("linkRecorded"))
      await queryClient.invalidateQueries({ queryKey: ["related", draftId] })
    } catch (caught) {
      setMessage(failure(caught, t("conflict")))
    }
  }
  return (
    <Surface className="grid gap-2 p-5 sm:p-6">
      <h2 className="serif text-3xl">{t("relatedTitle")}</h2>
      <p>{t("relatedNote")}</p>
      {!hasPoint ? <p className="text-muted">{t("noMapPoint")}</p> : null}
      {hasPoint && related.isSuccess && candidates.length === 0 ? <p>{t("noRelated")}</p> : null}
      {related.data?.truncated ? <p>{t("truncatedList")}</p> : null}
      {candidates.length > 0 ? (
        <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={expanded} onToggle={(event) => setExpanded(event.currentTarget.open)}>
          <summary className="cursor-pointer font-semibold text-navy">{t("relatedTitle")} ({candidates.length})</summary>
          {expanded ? (
            <div className="mt-3 grid gap-3">
              <ul className="grid gap-2">{candidates.map((item) => {
                const distance = item.distance_band_m == null ? "" : `${t("distanceBand")} ${item.distance_band_m} m`
                const score = item.semantic_score == null ? "" : `${t("semanticScore")} ${item.semantic_score.toFixed(3)}`
                return (
                  <li key={item.issue_id} className="grid gap-2 border border-line bg-white px-3 py-2">
                    <p>{[codeLabel(t, "category", item.category), codeLabel(t, "relationship", item.relationship), distance, score, codeLabel(t, "precision", item.location_precision), item.explanation].filter(Boolean).join(" · ")}</p>
                    {issueId ? (
                      <div className="grid gap-2">
                        <Field label={t("linkStatement")}><textarea className={`${control} min-h-20 py-2`} value={statements[item.issue_id] ?? ""} onChange={(event) => setStatements((current) => ({ ...current, [item.issue_id]: event.target.value }))} /></Field>
                        <Button type="button" tone="quiet" disabled={!(statements[item.issue_id] ?? "").trim()} onClick={() => void confirm(item.issue_id)}>{t("confirmSameIssue")}</Button>
                      </div>
                    ) : null}
                  </li>
                )
              })}</ul>
              <ul>{(related.data?.limitations ?? []).map((item) => <li key={item} className="text-muted">{item}</li>)}</ul>
            </div>
          ) : null}
        </details>
      ) : null}
      <Notice>{message}</Notice>
    </Surface>
  )
}

function sourceNames(t: (key: string, options?: { defaultValue?: string }) => string, data: CaseDetail, history: ResolutionVersion[], events: TimelineEvent[]) {
  const names: Record<string, string> = {}
  for (const task of data.tasks) if (task.id) names[task.id] = task.action
  for (const item of data.work_evidence ?? []) names[item.id] = sizedWork(t, data.tasks, item)
  for (const event of events) if (event.id) names[event.id] = eventCaption(t, event, data.tasks, data.work_evidence ?? [])
  if (data.issue) names[data.issue.id] = [codeLabel(t, "category", data.issue.category), data.issue.location].filter(Boolean).join(" · ")
  for (const evidenceId of data.evidence_ids ?? []) if (names[evidenceId] === undefined) names[evidenceId] = t("citizenPhotograph")
  for (const item of history) {
    names[item.id] = `${t("version")} ${item.version}`
    if (item.response_id && item.official_response) names[item.response_id] = item.official_response
  }
  return names
}

function SourceList({ manifest, names, events }: { manifest: Record<string, unknown>; names: Record<string, string>; events: TimelineEvent[] }) {
  const { t } = useTranslation()
  const entries = Object.entries(manifest).filter((entry): entry is [string, unknown[]] => Array.isArray(entry[1]))
  const eventOrder = new Map(events.flatMap((event, index) => event.id ? [[event.id, index] as const] : []))
  if (entries.length === 0) return null
  return (
    <dl className="grid gap-2 border border-line bg-white px-4 py-3">
      <div><dt className="serif text-xl">{t("sourcesCited")}</dt></div>
      {entries.map(([key, value]) => {
        const ids = value.map(String)
        if (key === "event_ids") ids.sort((left, right) => (eventOrder.get(left) ?? Number.MAX_SAFE_INTEGER) - (eventOrder.get(right) ?? Number.MAX_SAFE_INTEGER))
        return (
          <div key={key}>
            <dt className="text-muted">{codeLabel(t, "source", key)}</dt>
            <dd>{ids.length === 0 ? "—" : <ul>{ids.map((id) => {
              const name = names[id]
              return <li key={id}>{name ? <span className="block">{name}</span> : null}<span className="text-muted">{id}</span></li>
            })}</ul>}</dd>
          </div>
        )
      })}
    </dl>
  )
}

function EscalationPanel({ caseId, canCreate, tasks, reasons, dimensions, decision, dossier, history, names, events, onCreated, onReload, content, setContent }: { caseId: string; canCreate: boolean; tasks: RoutingTask[]; reasons?: { task: string; prerequisite: string; reason: string }[]; dimensions?: CaseDetail["dimensions"]; decision?: CitizenDecision; dossier?: Escalation; history: ResolutionVersion[] | null; names: Record<string, string>; events: TimelineEvent[]; onCreated: (id: string) => void; onReload: () => Promise<void>; content: string; setContent: (value: string) => void }) {
  const { t } = useTranslation()
  const [error, setError] = useState("")
  const openTasks = tasks.filter((task) => task.status && task.status !== "COMPLETED" && task.status !== "CANCELLED")
  const cited = Array.isArray(dossier?.source_manifest?.assessment_ids) ? new Set(dossier.source_manifest.assessment_ids.map(String)) : null
  const omitted = history && cited ? history.filter((item) => !cited.has(item.id)) : null
  async function create() {
    setError("")
    try {
      const key = rememberKey(sessionStorage, `escalation:${caseId}`)
      const created = await api<Escalation>(`/api/v1/cases/${caseId}/escalations`, { method: "POST", headers: { "Idempotency-Key": key } })
      onCreated(created.id)
      setContent(created.content)
      await onReload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function save() {
    if (!dossier) return
    try {
      await api(`/api/v1/escalations/${dossier.id}`, { method: "PATCH", body: JSON.stringify({ content, version: dossier.version }) })
      await onReload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  async function approve() {
    if (!dossier) return
    try {
      await api(`/api/v1/escalations/${dossier.id}/approve`, { method: "POST", body: JSON.stringify({ version: dossier.version, content_hash: dossier.content_hash }) })
      await onReload()
    } catch (caught) { setError(failure(caught, t("conflict"))) }
  }
  function saveFile(blob: Blob, name: string) {
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = name
    link.click()
    URL.revokeObjectURL(url)
  }
  async function download() {
    if (!dossier) return
    try {
      saveFile(new Blob([await apiText(`/api/v1/escalations/${dossier.id}/export`, { method: "POST" })], { type: "text/plain" }), `nagarsuno-${dossier.id}.txt`)
    } catch (caught) { setError(failure(caught, t("exportFailed"))) }
  }
  async function downloadJson() {
    if (!dossier) return
    try {
      const record = await api<unknown>(`/api/v1/escalations/${dossier.id}/export.json`, { method: "POST" })
      saveFile(new Blob([JSON.stringify(record, null, 2)], { type: "application/json" }), `nagarsuno-${dossier.id}.json`)
    } catch (caught) { setError(failure(caught, t("exportFailed"))) }
  }
  async function sendDraft() {
    if (!dossier) return
    setError("")
    try {
      await api(`/api/v1/escalations/${dossier.id}/submit`, { method: "POST" })
    } catch (caught) { setError(failure(caught, t("conflict"))) }
    await onReload()
  }
  async function downloadPdf() {
    if (!dossier) return
    try {
      saveFile(await apiBlob(`/api/v1/escalations/${dossier.id}/export.pdf`, { method: "POST" }), "nagarsuno-escalation.pdf")
    } catch (caught) { setError(failure(caught, t("exportFailed"))) }
  }
  return (
    <Surface className="grid gap-3 p-5 sm:p-6">
      <h2 className="serif text-3xl">{t("dossier")}</h2>
      <p>{t("sentFalse")}</p>
      {dimensions ? <p>{t("physicalResolution")}: {dimensions.physical_resolution_established ? t("yes") : t("no")}</p> : null}
      {dimensions ? <p>{t("evidenceState")}: {textValue(t, dimensions.evidence_assessment)}</p> : null}
      <DecisionLine decision={decision} />
      {openTasks.length === 0 ? <p>{t("unresolvedTasks")}: {t("no")}</p> : <div><p>{t("unresolvedTasks")}</p><ul className="grid gap-2">{openTasks.map((task) => {
        const prerequisite = task.depends_on ? tasks.find((item) => item.key === task.depends_on) : undefined
        const reason = reasons?.find((item) => item.task === task.key)?.reason
        return <li key={task.id ?? task.key}><p>{task.action}{task.status ? <> · <StatusLine code={task.status} /></> : null}</p>{task.agency ? <p>{task.agency}</p> : null}{prerequisite ? <p>{t("afterTask")} {prerequisite.action}</p> : null}{reason ? <p>{t("providerReason")}: {reason}</p> : null}</li>
      })}</ul></div>}
      {canCreate ? <Button type="button" onClick={() => void create()}>{t("prepareEscalation")}</Button> : null}
      {dossier ? (
        <>
          <p>{t("currentVersion")} {dossier.version} · {dossier.approved ? t("approvedForDownload") : t("notApproved")} · {t("contentHash")} {dossier.content_hash}</p>
          <p className="text-muted">{t("editInvalidates")}</p>
          {content !== dossier.content ? <p>{t("unsavedDraft")}</p> : null}
          {dossier.source_manifest ? <SourceList manifest={dossier.source_manifest} names={names} events={events} /> : null}
          {omitted && omitted.length > 0 ? <div><p>{t("checksNotCited")}</p><ul>{omitted.map((item) => <li key={item.id}>{t("version")} {item.version}: <StatusLine code={item.outcome} /></li>)}</ul></div> : null}
          {omitted && omitted.length === 0 ? <p>{t("checksAllCited")}</p> : null}
          <Field label={t("dossierText")}><textarea className={`${control} min-h-64 py-2`} value={content} onChange={(event) => setContent(event.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            <Button type="button" tone="quiet" disabled={content === dossier.content} onClick={() => void save()}>{t("saveDossier")}</Button>
            <Button type="button" disabled={content !== dossier.content || dossier.approved} onClick={() => void approve()}>{t("approveExport")}</Button>
            <Button type="button" tone="quiet" disabled={!dossier.approved} onClick={() => void download()}>{t("downloadExport")}</Button>
            <Button type="button" tone="quiet" disabled={!dossier.approved} onClick={() => void downloadJson()}>{t("downloadJson")}</Button>
            <Button type="button" tone="quiet" disabled={!dossier.approved} onClick={() => void downloadPdf()}>{t("downloadPdf")}</Button>
            <Button type="button" disabled={!dossier.approved || content !== dossier.content} onClick={() => void sendDraft()}>{t("sendDraft")}</Button>
          </div>
        </>
      ) : <p>{t("dossierEmpty")}</p>}
      <Notice>{error}</Notice>
    </Surface>
  )
}
