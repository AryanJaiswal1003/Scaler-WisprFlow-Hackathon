import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router-dom"
import { useAuth } from "../../auth"
import { codeLabel } from "../../components/form"
import { Button, DecisionLine, DimensionList, EmptyState, Notice, ResponsibilityList, StatusLine, Surface, VoiceActionIcon } from "../../components/ui"
import type { Capabilities, CaseDetail, CaseSummary, CitizenDecision, Consent, Conversation, ConversationSummary, DeletionJob, Draft, NotificationItem, Policy } from "../../domain"
import { latestGranted } from "../../domain"
import { currentInterfaceLanguage } from "../../i18n"
import { api } from "../../services/api"
import { savePendingEvidence } from "../../services/pendingEvidence"
import { AnalyticsPanel } from "../analytics/AnalyticsPanel"
import { useVoiceDictation } from "../report/dictation"

const ACTIVE_REPORT_PREVIEW_COUNT = 12

function OpenTaskList({ detail }: { detail?: CaseDetail }) {
  const { t } = useTranslation()
  const tasks = openTaskActions(detail)
  if (tasks.length === 0) return null
  return (
    <div>
      <p>{t("unresolvedTasks")}</p>
      <ul className="grid gap-2">{tasks.map((task) => {
        const prerequisite = task.depends_on ? detail?.tasks.find((item) => item.key === task.depends_on) : undefined
        const reason = detail?.routing_snapshot?.dependencies?.find((item) => item.task === task.key)?.reason
        return (
          <li key={task.id ?? task.key}>
            <p>{task.action}{task.status ? <> · <StatusLine code={task.status} /></> : null}</p>
            {task.agency ? <p>{task.agency}</p> : null}
            {prerequisite ? <p>{t("afterTask")} {prerequisite.action}</p> : null}
            {reason ? <p>{t("providerReason")}: {reason}</p> : null}
          </li>
        )
      })}</ul>
    </div>
  )
}

function useDrafts(ids: string[]) {
  return useQueries({
    queries: ids.map((draftId) => ({
      queryKey: ["draft", draftId],
      queryFn: () => api<Draft>(`/api/v1/complaint-drafts/${draftId}`),
    })),
  })
}

function useCaseDetails(ids: string[]) {
  return useQueries({
    queries: ids.map((caseId) => ({
      queryKey: ["case", caseId],
      queryFn: () => api<CaseDetail>(`/api/v1/cases/${caseId}`),
    })),
  })
}

function useDecisions(ids: string[]) {
  return useQueries({
    queries: ids.map((caseId) => ({
      queryKey: ["feedback", caseId],
      queryFn: () => api<CitizenDecision[]>(`/api/v1/cases/${caseId}/feedback`),
    })),
  })
}

function latestDecision(ids: string[], decisions: { data?: CitizenDecision[] }[], caseId: string) {
  return decisions[ids.indexOf(caseId)]?.data?.at(-1)
}

function openTaskActions(detail?: CaseDetail) {
  return (detail?.tasks ?? []).filter((task) => task.status && task.status !== "COMPLETED" && task.status !== "CANCELLED")
}

export function Home() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const id = useAuth((state) => state.principal?.id)
  const queryClient = useQueryClient()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const consents = useQuery({ queryKey: ["consents", id], queryFn: () => api<Consent[]>("/api/v1/users/me/consents") })
  const cases = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseSummary[]>("/api/v1/cases") })
  const conversations = useQuery({ queryKey: ["conversations", id], queryFn: () => api<ConversationSummary[]>("/api/v1/conversations") })
  const [jobs, setJobs] = useState<Record<string, { job: DeletionJob; label: string }>>({})
  const [cancelledConversations, setCancelledConversations] = useState<Record<string, string>>({})
  const [removalError, setRemovalError] = useState("")
  const [quickText, setQuickText] = useState(() => sessionStorage.getItem("nagarsuno.landingText") ?? "")
  const [openReportsExpanded, setOpenReportsExpanded] = useState(false)
  const [activeReportsExpanded, setActiveReportsExpanded] = useState(false)
  const [additionalReportsExpanded, setAdditionalReportsExpanded] = useState(false)
  const [conversationsExpanded, setConversationsExpanded] = useState(false)
  useEffect(() => {
    const text = sessionStorage.getItem("nagarsuno.landingText")
    if (!text) return
    const timeout = window.setTimeout(() => {
      if (sessionStorage.getItem("nagarsuno.landingText") === text) sessionStorage.removeItem("nagarsuno.landingText")
    }, 1000)
    return () => window.clearTimeout(timeout)
  }, [])
  const [starting, setStarting] = useState(false)
  const [attachmentsOpen, setAttachmentsOpen] = useState(false)
  const consentGranted = latestGranted(consents.data ?? [], "CONVERSATION_STORAGE")
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")
  const documentAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type === "application/pdf").join(",")
  const videoAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("video/")).join(",")
  const liveVoiceAvailable = Boolean(capabilities.data?.voice.live_voice.available)
  const dictation = useVoiceDictation({
    policyVersion: policy.data?.version,
    unavailableMessage: t("microphoneUnavailable"),
    failedMessage: t("liveVoiceUnavailable"),
    onError: setRemovalError,
    onTranscript: (transcript) => setQuickText((current) => [current.trim(), transcript.trim()].filter(Boolean).join(" ")),
  })
  const micLabel = dictation.recording ? t("stopAndTranscribe") : liveVoiceAvailable ? t("startLiveVoice") : t("guidedReport")
  async function beginReport(mode: "text" | "simulation", text = "") {
    if (starting) return
    setStarting(true)
    setRemovalError("")
    try {
      if (!consentGranted && policy.data) {
        await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "CONVERSATION_STORAGE", granted: true, policy_version: policy.data.version }) })
      }
      const created = await api<Conversation>("/api/v1/conversations", { method: "POST", body: JSON.stringify({ language: currentInterfaceLanguage(i18n.resolvedLanguage ?? i18n.language) }) })
      const trimmed = text.trim()
      if (trimmed) sessionStorage.setItem(`nagarsuno.quickText:${created.id}`, trimmed)
      navigate(`/app/report/${created.id}${mode === "simulation" ? "?mode=simulation&start=voice" : ""}`)
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : t("unavailable"))
    } finally {
      setStarting(false)
    }
  }
  async function attach(file: File | null) {
    if (!file) return
    try {
      await savePendingEvidence(file)
      await beginReport("text", quickText)
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  function useMic() {
    if (!liveVoiceAvailable) {
      void beginReport("simulation", quickText)
      return
    }
    void dictation.toggle()
  }
  function rememberJob(conversationId: string, label: string, job: DeletionJob) {
    setJobs((current) => ({ ...current, [conversationId]: { job, label } }))
  }
  async function removeConversation(conversationId: string, label: string) {
    setRemovalError("")
    try {
      const job = await api<DeletionJob>(`/api/v1/conversations/${conversationId}`, { method: "DELETE" })
      rememberJob(conversationId, label, job)
      await queryClient.invalidateQueries({ queryKey: ["conversations", id] })
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  async function cancelConversation(conversationId: string, label: string) {
    setRemovalError("")
    try {
      await api(`/api/v1/conversations/${conversationId}/cancel`, { method: "POST" })
      setCancelledConversations((current) => ({ ...current, [conversationId]: label }))
      await queryClient.invalidateQueries({ queryKey: ["conversations", id] })
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  async function retryCleanup(conversationId: string, label: string, jobId: string) {
    setRemovalError("")
    try {
      const job = await api<DeletionJob>(`/api/v1/conversation-deletions/${jobId}/retry`, { method: "POST" })
      rememberJob(conversationId, label, job)
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  const caseIds = (cases.data ?? []).map((item) => item.id)
  const details = useCaseDetails(caseIds)
  const decisions = useDecisions(caseIds)
  const byCase = new Map(details.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))
  const draftIds = [...new Set((conversations.data ?? []).flatMap((item) => item.draft_id ? [item.draft_id] : []))]
  const draftQueries = useDrafts(draftIds)
  const byDraft = new Map(draftQueries.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))
  const waiting = (cases.data ?? []).filter((item) => item.status === "AWAITING_CITIZEN_VERIFICATION")
  const openReports = (conversations.data ?? []).filter((item) => item.pending && !item.case_id && item.status !== "CANCELLED")
  const visibleActiveReports = (cases.data ?? []).slice(0, ACTIVE_REPORT_PREVIEW_COUNT)
  const additionalActiveReports = (cases.data ?? []).slice(ACTIVE_REPORT_PREVIEW_COUNT)
  const openWork = [...byCase.values()].reduce((count, detail) => count + openTaskActions(detail).length, 0)
  const mappedReports = (cases.data ?? []).filter((item) => item.latitude != null && item.longitude != null).length
  const loadFailed = capabilities.isError || policy.isError || consents.isError || cases.isError || conversations.isError
  function activeReportCard(item: CaseSummary) {
    return (
      <li key={item.id}><Surface className="grid gap-3 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusLine code={item.status} />
          {item.latitude != null && item.longitude != null ? <span className="rounded-full bg-[#f6f7f9] px-3 py-1 text-sm text-muted">{t("reportsOnMap")}</span> : null}
        </div>
        <Link className="serif text-2xl leading-tight" to={`/app/complaints/${item.id}`}>{item.description}</Link>
        <p className="text-muted">{[codeLabel(t, "category", item.category), item.location].filter(Boolean).join(" · ")}</p>
        <DimensionList dimensions={byCase.get(item.id)?.dimensions} />
        <DecisionLine decision={latestDecision(caseIds, decisions, item.id)} />
        <ResponsibilityList routing={byCase.get(item.id)?.routing_snapshot} />
        {item.latitude != null && item.longitude != null ? <p>{item.latitude}, {item.longitude}</p> : <p>{t("noMapPoint")}</p>}
        <OpenTaskList detail={byCase.get(item.id)} />
      </Surface></li>
    )
  }
  return (
    <div className="grid gap-8">
      {loadFailed ? <Notice>{t("unavailable")}</Notice> : null}
      <div className="mx-auto w-full min-w-0 max-w-full overflow-x-clip rounded-civic-xl border border-line bg-white px-4 py-10 text-center text-ink shadow-civic-lg sm:px-8 sm:py-14">
        <p className="mx-auto w-fit rounded-full bg-soft-accent px-4 py-2 text-sm font-semibold text-teal">{t("homeModeLabel")}</p>
        <h1 className="mt-5 text-3xl leading-tight text-navy sm:text-5xl">{t("whatNeedsFixing")}</h1>
        <p className="mx-auto mt-3 max-w-2xl text-base text-muted sm:text-lg">{t("homeLead")}</p>
        <div className="mx-auto mt-8 max-w-3xl text-left">
          <label className="sr-only" htmlFor="home-report-text">{t("whatNeedsFixing")}</label>
          <div className="flex min-h-16 items-center gap-2 rounded-[2rem] border border-line bg-elevated px-3 py-2 shadow-civic-md sm:min-h-14 sm:rounded-full">
            <button type="button" className="grid h-10 w-10 shrink-0 place-items-center rounded-full text-ink hover:bg-soft-accent" onClick={() => setAttachmentsOpen((open) => !open)} aria-label={t("addEvidence")} title={(capabilities.data?.evidence.media_types ?? []).join(", ")}>
              <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
            </button>
            <textarea id="home-report-text" rows={1} className="min-h-12 flex-1 resize-none border-0 bg-transparent px-1 py-2 text-sm leading-snug text-ink outline-none placeholder:text-muted sm:min-h-10 sm:text-base" placeholder={t("homePromptPlaceholder")} value={quickText} onChange={(event) => setQuickText(event.target.value)} />
            <div className="flex shrink-0 items-center gap-2">
              <span className="hidden items-center gap-1 rounded-full px-2 py-1 text-sm text-muted sm:flex">
                {t("homeModeLabel")}
                <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true"><path d="m8 10 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </span>
              <button type="button" className="grid h-10 w-10 place-items-center rounded-full text-teal hover:bg-soft-accent disabled:opacity-50" disabled={starting || !policy.data} aria-label={micLabel} onClick={useMic}>
                <VoiceActionIcon recording={dictation.recording} live={liveVoiceAvailable} />
              </button>
              {quickText.trim() ? (
                <button type="button" className="grid h-10 w-10 place-items-center rounded-full bg-teal text-white disabled:opacity-50" disabled={starting || !policy.data} aria-label={t("sendAnswer")} onClick={() => void beginReport("text", quickText)}>
                  <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 18V6M7 11l5-5 5 5" fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
                </button>
              ) : null}
            </div>
          </div>
          {attachmentsOpen ? (
            <div className="mt-3 flex flex-wrap gap-2 rounded-civic-xl border border-line bg-white p-3 text-sm text-ink shadow-civic-sm">
              <label className="cursor-pointer rounded-full bg-soft-accent px-4 py-2">{t("attachPhoto")}<input className="sr-only" type="file" accept={imageAccept} onChange={(event) => void attach(event.target.files?.[0] ?? null)} /></label>
              <label className="cursor-pointer rounded-full bg-soft-accent px-4 py-2">{t("takePicture")}<input className="sr-only" type="file" accept={imageAccept} capture="environment" onChange={(event) => void attach(event.target.files?.[0] ?? null)} /></label>
              <label className="cursor-pointer rounded-full bg-soft-accent px-4 py-2">{t("attachDocument")}<input className="sr-only" type="file" accept={documentAccept} onChange={(event) => void attach(event.target.files?.[0] ?? null)} /></label>
              <label className="cursor-pointer rounded-full bg-soft-accent px-4 py-2">{t("attachVideo")}<input className="sr-only" type="file" accept={videoAccept} onChange={(event) => void attach(event.target.files?.[0] ?? null)} /></label>
            </div>
          ) : null}
          {dictation.recording ? <div className="mt-3 flex min-h-11 items-center gap-1 rounded-full border border-line bg-white px-4 text-teal shadow-civic-sm" role="status" aria-label={t("listening")}>{Array.from({ length: 32 }).map((_, index) => <span key={index} className="h-1 w-1 rounded-full bg-current odd:h-3 even:h-2" />)}</div> : null}
          <div className="mt-6 grid gap-3 text-sm text-muted sm:ml-4">
            <Link to="/app/report" className="flex items-center gap-3 hover:text-ink">
              <span className="grid h-5 w-5 place-items-center rounded bg-teal text-[10px] text-white" aria-hidden="true">◆</span>
              {t("homeSuggestionReport")}
            </Link>
            <a href="#active-reports" className="flex items-center gap-3 hover:text-ink">
              <span className="grid h-5 w-5 place-items-center rounded bg-confirmed text-[10px] text-white" aria-hidden="true">▣</span>
              {t("homeSuggestionTrack")}
            </a>
          </div>
        </div>
      </div>
      <section className="grid min-w-0 max-w-full gap-3 sm:grid-cols-4">
        {[
          [t("activeReports"), cases.data?.length ?? 0],
          [t("reportsOnMap"), mappedReports],
          [t("unresolvedTasks"), openWork],
          [t("awaitingVerification"), waiting.length],
        ].map(([label, value]) => (
          <Surface key={String(label)} className="px-4 py-4">
            <p className="text-sm text-muted">{label}</p>
            <p className="mt-1 text-3xl text-navy">{value}</p>
          </Surface>
        ))}
      </section>
      {waiting.length > 0 ? (
        <section>
          <h2 className="serif text-2xl">{t("awaitingVerification")}</h2>
          <ul className="mt-3 grid gap-2">{waiting.map((item) => <li key={item.id}><Link to={`/app/complaints/${item.id}`}>{item.description}</Link></li>)}</ul>
        </section>
      ) : null}
      {Object.entries(cancelledConversations).map(([conversationId, label]) => (
        <Surface key={conversationId} className="grid gap-1 p-5">
          <p className="font-semibold text-navy">{t("conversationCancelled")}</p>
          <p className="text-muted">{t("conversationCancelledNotice")}</p>
          <p>{label}</p>
        </Surface>
      ))}
      {openReports.length > 0 ? <details className="min-w-0 max-w-full overflow-x-clip rounded-civic-xl border border-line bg-white p-5 shadow-civic-md" open={openReportsExpanded} onToggle={(event) => setOpenReportsExpanded(event.currentTarget.open)}>
        <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("continueReport")} ({openReports.length})</summary>
        {openReportsExpanded ? <ul className="mt-3 grid gap-2">
          {openReports.map((item) => {
            const draft = item.draft_id ? byDraft.get(item.draft_id) : undefined
            const label = draft?.description || item.question || item.id
            return (
              <li key={item.id}><Surface className="grid gap-1 p-5">
                <Link to={`/app/report/${item.id}`}>{label}</Link>
                {draft ? <p>{[codeLabel(t, "category", draft.category), draft.location].filter(Boolean).join(" · ")}</p> : null}
                {draft ? <p>{draft.confirmed_version === draft.version ? t("confirmed") : t("notConfirmed")}</p> : null}
                {draft && draft.confirmed_version === draft.version ? <p>{t("submitComplaint")}</p> : null}
                {draft && (draft.latitude == null || draft.longitude == null) ? <p>{t("draftNoPoint")}</p> : null}
                <div><Button type="button" tone="quiet" onClick={() => void cancelConversation(item.id, label)}>{t("cancelConversation")}</Button></div>
              </Surface></li>
            )
          })}
        </ul> : null}
      </details> : null}
      <AnalyticsPanel />
      <details id="active-reports" className="min-w-0 max-w-full overflow-x-clip rounded-civic-xl border border-line bg-white p-5 shadow-civic-md" open={activeReportsExpanded} onToggle={(event) => setActiveReportsExpanded(event.currentTarget.open)}>
        <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("activeReports")} ({cases.data?.length ?? 0})</summary>
        {activeReportsExpanded ? <ul className="pinboard-grid mt-3">
          {visibleActiveReports.map(activeReportCard)}
          {additionalActiveReports.length > 0 ? (
            <li className="pinboard-span-all">
              <details className="rounded-civic-xl border border-line bg-elevated p-4" open={additionalReportsExpanded} onToggle={(event) => setAdditionalReportsExpanded(event.currentTarget.open)}>
                <summary className="cursor-pointer text-lg font-semibold text-navy">{t("moreActiveReports")} ({additionalActiveReports.length})</summary>
                {additionalReportsExpanded ? <ul className="pinboard-grid mt-3">{additionalActiveReports.map(activeReportCard)}</ul> : null}
              </details>
            </li>
          ) : null}
          {cases.data?.length === 0 ? <li><EmptyState title={t("activeReports")} message={t("noComplaints")} /></li> : null}
        </ul> : null}
      </details>
      <details className="min-w-0 max-w-full overflow-x-clip rounded-civic-xl border border-line bg-white px-5 py-4 shadow-civic-md" open={conversationsExpanded} onToggle={(event) => setConversationsExpanded(event.currentTarget.open)}>
        <summary className="cursor-pointer text-2xl font-semibold text-navy">{t("yourConversations")}</summary>
        {conversationsExpanded ? <div className="mt-3 grid gap-3">
          <p className="text-muted">{t("removalKeepsComplaint")}</p>
          <ul className="grid gap-3">
            {(conversations.data ?? []).map((item) => {
              const remembered = jobs[item.id]
              const draft = item.draft_id ? byDraft.get(item.draft_id) : undefined
              const label = draft?.description || item.question || item.id
              const cancellable = !item.draft_id && !item.case_id && item.status !== "CANCELLED"
              return (
                <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-line py-3">
                  <span>{label}</span>
                  <span className="text-muted">{item.status === "CANCELLED" ? t("conversationArchiveCancelled") : null}</span>
                  <span className="flex flex-wrap gap-2">
                    {cancellable ? <Button type="button" tone="quiet" onClick={() => void cancelConversation(item.id, label)}>{t("cancelConversation")}</Button> : null}
                    {remembered ? <span>{t("removalStatus")}: {codeLabel(t, "status", remembered.job.status)}</span> : <Button type="button" tone="quiet" onClick={() => void removeConversation(item.id, label)}>{t("removeConversation")}</Button>}
                    {remembered && remembered.job.status !== "COMPLETED" ? <Button type="button" tone="quiet" onClick={() => void retryCleanup(item.id, label, remembered.job.job_id)}>{t("retryCleanup")}</Button> : null}
                  </span>
                </li>
              )
            })}
            {Object.entries(jobs).filter(([conversationId]) => !(conversations.data ?? []).some((item) => item.id === conversationId)).map(([conversationId, remembered]) => (
              <li key={conversationId} className="flex flex-wrap items-center justify-between gap-3 border-b border-line py-3">
                <span>{remembered.label}</span>
                <span>{t("removalStatus")}: {codeLabel(t, "status", remembered.job.status)}</span>
                {remembered.job.status !== "COMPLETED" ? <Button type="button" tone="quiet" onClick={() => void retryCleanup(conversationId, remembered.label, remembered.job.job_id)}>{t("retryCleanup")}</Button> : null}
              </li>
            ))}
          </ul>
          {removalError ? <p role="alert">{removalError}</p> : null}
        </div> : null}
      </details>
    </div>
  )
}

export function Notifications({ caseBase = "/app/complaints" }: { caseBase?: string }) {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const queryClient = useQueryClient()
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const notes = useQuery({ queryKey: ["notifications", id], queryFn: () => api<NotificationItem[]>("/api/v1/notifications"), refetchInterval: 20000 })
  const cases = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseSummary[]>("/api/v1/cases") })
  const complaints = new Map((cases.data ?? []).map((item) => [item.id, item]))
  const caseIds = [...new Set((notes.data ?? []).flatMap((note) => note.case_id ? [note.case_id] : []))]
  const details = useCaseDetails(caseIds)
  const decisions = useDecisions(caseIds)
  const byCase = new Map(details.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))
  async function read(noteId: string) {
    await api(`/api/v1/notifications/${noteId}/read`, { method: "POST" })
    await queryClient.invalidateQueries({ queryKey: ["notifications", id] })
  }
  return (
    <div className="grid gap-4">
      <h1 className="serif text-4xl text-navy">{t("notifications")}</h1>
      <p className="text-muted">{t("notificationsLead")}</p>
      <ul className="grid gap-3">
        {(notes.data ?? []).map((note) => {
          const complaint = note.case_id ? complaints.get(note.case_id) : undefined
          const detail = note.case_id ? byCase.get(note.case_id) : undefined
          const description = complaint?.description ?? detail?.description
          const status = complaint?.status ?? detail?.status
          const expandedNote = expanded[note.id] === true
          return (
            <li key={note.id} className="grid gap-2 rounded-3xl bg-white px-5 py-4 shadow-[0_8px_30px_rgba(17,24,39,0.06)]">
              <time className="text-sm text-muted" dateTime={note.created_at}>{new Date(note.created_at).toLocaleString()}</time>
              <p className="text-lg text-navy">{note.message}</p>
              {note.case_id && description ? (
                <>
                  <p><Link to={`${caseBase}/${note.case_id}`}>{description}</Link>{status ? <> · <StatusLine code={status} /></> : null}</p>
                  <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={expandedNote} onToggle={(event) => setExpanded((current) => ({ ...current, [note.id]: event.currentTarget.open }))}>
                    <summary className="cursor-pointer font-semibold text-navy">{t("notificationCaseContext")}</summary>
                    {expandedNote ? <div className="mt-3 grid gap-3">
                      <DimensionList dimensions={detail?.dimensions} />
                      <DecisionLine decision={latestDecision(caseIds, decisions, note.case_id)} />
                      <ResponsibilityList routing={detail?.routing_snapshot} />
                      {complaint?.latitude != null && complaint.longitude != null ? <p>{complaint.latitude}, {complaint.longitude}</p> : detail?.issue?.latitude != null && detail.issue.longitude != null ? <p>{detail.issue.latitude}, {detail.issue.longitude}</p> : <p>{t("noMapPoint")}</p>}
                      <OpenTaskList detail={detail} />
                    </div> : null}
                  </details>
                </>
              ) : null}
              {note.case_id && !description ? <Link to={`${caseBase}/${note.case_id}`}>{t("openCase")}</Link> : null}
              <p className="text-muted">{note.read_at ? t("read") : t("unread")}</p>
              {!note.read_at ? <button className="min-h-11 w-fit underline" type="button" onClick={() => void read(note.id)}>{t("markRead")}</button> : null}
            </li>
          )
        })}
        {notes.data?.length === 0 ? <li><EmptyState title={t("notifications")} message={t("noNotifications")} /></li> : null}
      </ul>
    </div>
  )
}
