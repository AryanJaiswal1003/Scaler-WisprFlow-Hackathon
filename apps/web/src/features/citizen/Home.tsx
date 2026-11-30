import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowRight, BellRing, CircleCheck, Hourglass, Inbox, MapPin, PencilLine, X } from "lucide-react"
import { useMemo, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router-dom"
import { PromptSuggestion } from "@/components/kit/prompt-suggestion"
import { FluidTabs } from "@/components/watermelon/fluid-tabs"
import { NotificationStack } from "@/components/watermelon/notification-list"
import { cn } from "@/lib/utils"
import { useAuth } from "../../auth"
import { CategoryBadge, JourneyTracker, ListenButton, LoadingLine, VoiceComposer, When } from "../../components/civic"
import { noticeKey, relativeTime } from "../report/human"
import type { TFunction } from "i18next"

import { Notice } from "../../components/ui"
import type { Capabilities, CaseOverview, CaseSummary, ConversationSummary, Draft, NotificationItem, Policy } from "../../domain"
import { currentInterfaceLanguage } from "../../i18n"
import { ApiError, api } from "../../services/api"
import { savePendingEvidence } from "../../services/pendingEvidence"
import { startReport } from "../report/start"
import { isNextStep, journey, nextStepFromStatus, type NextStep } from "./journey"

/** The update in the person's language; the stored English text if the kind is unknown. */
function noticeText(t: TFunction, note: { kind?: string | null; message: string }) {
  const key = noticeKey(note.kind)
  return key ? t(key, { defaultValue: note.message }) : note.message
}

type Tab = "all" | "needs" | "active" | "done"
const PAGE = 6

/** One request for the whole list; falls back to the plain list on older servers. */
async function loadOverview(): Promise<CaseOverview[]> {
  try {
    return await api<CaseOverview[]>("/api/v1/cases/overview")
  } catch (caught) {
    if (caught instanceof ApiError && [404, 405, 422].includes(caught.status)) return api<CaseSummary[]>("/api/v1/cases")
    throw caught
  }
}

export function stepOf(item: CaseOverview): NextStep {
  return isNextStep(item.next_step) ? item.next_step : nextStepFromStatus(item.status)
}


function ComplaintCard({ item, language }: { item: CaseOverview; language: string }) {
  const { t } = useTranslation()
  const step = stepOf(item)
  const state = journey(step)
  const agency = item.agencies?.[0] ?? item.open_tasks?.[0]?.agency
  return (
    <li className={cn("rise grid gap-4 rounded-civic-xl border bg-surface p-5 shadow-civic-sm transition hover:shadow-civic-md", state.needsYou ? "border-ember/50 ring-4 ring-peach" : "border-line")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <CategoryBadge category={item.category} />
        {item.created_at ? <span className="text-sm text-muted">{t("c_reportedOn", { date: relativeTime(item.created_at, language) })}</span> : null}
      </div>
      <div className="grid gap-1.5">
        <Link to={`/app/complaints/${item.id}`} className="type-card line-clamp-3 text-plum hover:underline">{item.description}</Link>
        {item.location ? <p className="flex items-start gap-1.5 text-muted"><MapPin className="mt-1 size-4 shrink-0" aria-hidden="true" />{item.location}</p> : null}
      </div>
      <JourneyTracker reached={state.reached} tone={state.tone} compact />
      <div className={cn("flex items-start gap-2 rounded-2xl px-3.5 py-3", state.needsYou ? "bg-peach text-ember-dark" : state.tone === "good" ? "bg-sage text-forest" : "bg-secondary text-ink")}>
        {state.needsYou ? <BellRing className="mt-0.5 size-5 shrink-0" aria-hidden="true" /> : state.tone === "good" ? <CircleCheck className="mt-0.5 size-5 shrink-0" aria-hidden="true" /> : <Hourglass className="mt-0.5 size-5 shrink-0" aria-hidden="true" />}
        <p className="font-semibold leading-snug">{t(`c_next_${step}`)}</p>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        {agency ? <p className="min-w-0 flex-1 text-sm text-muted"><span className="font-semibold text-ink">{t("c_officeWorking")}:</span> {agency}</p> : <span />}
        <Link to={`/app/complaints/${item.id}`} className={cn("inline-flex min-h-11 items-center gap-2 rounded-full px-5 font-semibold", state.needsYou ? "bg-ember text-white" : "bg-plum text-white")}>
          {state.needsYou ? t("c_isItFixed") : t("c_viewComplaint")}
          <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      </div>
    </li>
  )
}

export function Home() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const id = useAuth((state) => state.principal?.id)
  const queryClient = useQueryClient()
  const photoInput = useRef<HTMLInputElement>(null)
  const language = i18n.resolvedLanguage ?? "en"
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const cases = useQuery({ queryKey: ["cases-overview", id], queryFn: loadOverview })
  const conversations = useQuery({ queryKey: ["conversations", id], queryFn: () => api<ConversationSummary[]>("/api/v1/conversations") })
  const notifications = useQuery({ queryKey: ["notifications", id], queryFn: () => api<NotificationItem[]>("/api/v1/notifications") })
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [tab, setTab] = useState<Tab>("all")
  const [shown, setShown] = useState(PAGE)
  const [showAllDrafts, setShowAllDrafts] = useState(false)
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")

  const openReports = (conversations.data ?? []).filter((item) => item.pending && !item.case_id && item.status !== "CANCELLED")
  const drafts = useQueries({ queries: openReports.flatMap((item) => item.draft_id ? [{ queryKey: ["draft", item.draft_id], queryFn: () => api<Draft>(`/api/v1/complaint-drafts/${item.draft_id}`) }] : []) })
  const draftById = new Map(drafts.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))

  const rows = useMemo(() => cases.data ?? [], [cases.data])
  const buckets = useMemo(() => {
    const counts = { all: rows.length, needs: 0, active: 0, done: 0 }
    for (const row of rows) counts[journey(stepOf(row)).bucket] += 1
    return counts
  }, [rows])
  const visible = tab === "all" ? rows : rows.filter((row) => journey(stepOf(row)).bucket === tab)

  async function begin(words = text) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      const conversationId = await startReport({ text: words, language: currentInterfaceLanguage(language) })
      navigate(`/app/report/${conversationId}`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("c_somethingWrong"))
    } finally {
      setBusy(false)
    }
  }
  async function attach(file: File | null) {
    if (!file) return
    try {
      await savePendingEvidence(file)
      await begin()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("c_somethingWrong"))
    }
  }
  async function discard(conversationId: string) {
    setError("")
    try {
      await api(`/api/v1/conversations/${conversationId}/cancel`, { method: "POST" })
      await queryClient.invalidateQueries({ queryKey: ["conversations", id] })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("c_somethingWrong"))
    }
  }

  const updates = (notifications.data ?? []).slice(0, 4).map((note) => ({
    id: note.id,
    title: noticeText(t, note),
    time: relativeTime(note.created_at, language),
    to: note.case_id ? `/app/complaints/${note.case_id}` : undefined,
    unread: !note.read_at,
  }))

  return (
    <div className="grid gap-10 [&>*]:min-w-0">
      <section className="dawn-gradient grain overflow-hidden rounded-[2rem] border border-line px-4 py-8 text-center sm:px-10 sm:py-12">
        <p className="type-eyebrow text-ember">{t("c_namaste")}</p>
        <h1 className="type-title mt-2 text-plum">{t("c_homeTitle")}</h1>
        <div className="mx-auto mt-6 max-w-4xl">
          <VoiceComposer
            value={text}
            onChange={setText}
            onSubmit={() => void begin()}
              onVoiceSubmit={(words) => void begin(words)}
            label={t("whatNeedsFixing")}
            placeholder={t("c_placeholder")}
            serverVoice={Boolean(capabilities.data?.voice.live_voice.available)}
            policyVersion={policy.data?.version}
            busy={busy}
            disabled={!policy.data}
            onError={setError}
            onPhoto={imageAccept ? () => photoInput.current?.click() : undefined}
          />
          <input ref={photoInput} className="sr-only" type="file" accept={imageAccept} capture="environment" tabIndex={-1} aria-hidden="true" onChange={(event) => void attach(event.target.files?.[0] ?? null)} />
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {[t("c_example1"), t("c_example2"), t("c_example3")].map((example) => (
              <PromptSuggestion key={example} size="sm" className="h-auto min-h-9 whitespace-normal border-line bg-surface/80 px-3.5 py-1.5 text-left text-sm font-normal text-ink hover:bg-peach" onClick={() => setText(example)}>{example}</PromptSuggestion>
            ))}
          </div>
        </div>
      </section>

      <Notice>{error}</Notice>
      {cases.isError || conversations.isError ? <Notice>{t("c_somethingWrong")}</Notice> : null}

      {openReports.length > 0 ? (
        <section aria-labelledby="finish-title" className="grid gap-3">
          <div>
            <h2 id="finish-title" className="type-section text-plum">{t("c_finishReport")}</h2>
            <p className="text-muted">{t("c_finishReportHint")}</p>
          </div>
          <ul className="grid gap-2 md:grid-cols-2">
            {openReports.slice(0, showAllDrafts ? undefined : 4).map((item) => {
              const draft = item.draft_id ? draftById.get(item.draft_id) : undefined
              const label = draft?.description || t("c_reportProgress")
              return (
                <li key={item.id} className="flex items-center gap-3 rounded-civic-lg border border-line bg-surface p-3 pl-4 shadow-civic-sm">
                  <PencilLine className="size-5 shrink-0 text-ember" aria-hidden="true" />
                  <Link to={`/app/report/${item.id}`} className="line-clamp-2 min-w-0 flex-1 font-semibold text-ink hover:underline">{label}</Link>
                  <button type="button" onClick={() => void discard(item.id)} className="inline-flex min-h-10 items-center gap-1 rounded-full px-3 text-sm font-semibold text-muted hover:bg-secondary hover:text-ink">
                    <X className="size-4" aria-hidden="true" />{t("c_discard")}
                  </button>
                </li>
              )
            })}
          </ul>
          {openReports.length > 4 && !showAllDrafts ? <button type="button" onClick={() => setShowAllDrafts(true)} className="inline-flex min-h-11 w-fit items-center rounded-full border border-line bg-surface px-5 font-semibold text-ink hover:bg-secondary">{t("c_showMore")} ({openReports.length - 4})</button> : null}
        </section>
      ) : null}

      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_340px] [&>*]:min-w-0">
        <section id="active-reports" aria-labelledby="mine-title" className="grid content-start gap-4">
          <div className="flex min-w-0 flex-wrap items-end justify-between gap-3">
            <h2 id="mine-title" className="type-section text-plum">{t("c_myComplaints")}</h2>
            <FluidTabs
              label={t("c_myComplaints")}
              value={tab}
              onChange={(value) => { setTab(value as Tab); setShown(PAGE) }}
              tabs={[
                { id: "all", label: t("c_tabAll"), count: buckets.all },
                { id: "needs", label: t("c_tabNeedsYou"), count: buckets.needs },
                { id: "active", label: t("c_tabActive"), count: buckets.active },
                { id: "done", label: t("c_tabDone"), count: buckets.done },
              ]}
            />
          </div>
          {cases.isLoading ? <LoadingLine /> : null}
          {cases.data && rows.length === 0 ? (
            <div className="grid justify-items-center gap-3 rounded-civic-xl border border-dashed border-interactive-border bg-surface/60 px-6 py-12 text-center">
              <Inbox className="size-10 text-interactive-border" aria-hidden="true" />
              <p className="max-w-sm text-muted">{t("c_noComplaints")}</p>
            </div>
          ) : null}
          {rows.length > 0 && visible.length === 0 ? <p className="rounded-civic-lg bg-surface/60 px-4 py-6 text-center text-muted">{t("c_noneInTab")}</p> : null}
          <ul className="grid gap-4 md:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
            {visible.slice(0, shown).map((item) => <ComplaintCard key={item.id} item={item} language={language} />)}
          </ul>
          {visible.length > shown ? <button type="button" onClick={() => setShown((count) => count + PAGE)} className="inline-flex min-h-12 w-fit items-center justify-self-center rounded-full border border-line bg-surface px-6 font-semibold text-ink shadow-civic-sm hover:bg-secondary">{t("c_showMore")} ({visible.length - shown})</button> : null}
        </section>

        <aside aria-labelledby="updates-title" className="grid content-start gap-3">
          <div className="flex items-center justify-between gap-2">
            <h2 id="updates-title" className="type-section text-plum">{t("c_recentUpdates")}</h2>
            <Link to="/app/notifications" className="inline-flex min-h-10 items-center gap-1 rounded-full px-3 text-sm font-semibold text-ember hover:bg-peach">{t("c_seeAll")}<ArrowRight className="size-4" aria-hidden="true" /></Link>
          </div>
          <NotificationStack items={updates} expandLabel={t("c_showMore")} collapseLabel={t("c_hide")} emptyLabel={t("c_noUpdates")} />
        </aside>
      </div>
    </div>
  )
}

export function Notifications({ caseBase = "/app/complaints" }: { caseBase?: string }) {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const queryClient = useQueryClient()
  const notes = useQuery({ queryKey: ["notifications", id], queryFn: () => api<NotificationItem[]>("/api/v1/notifications"), refetchInterval: 20000 })
  const cases = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseSummary[]>("/api/v1/cases") })
  const complaints = new Map((cases.data ?? []).map((item) => [item.id, item]))
  const unread = (notes.data ?? []).filter((note) => !note.read_at).length
  async function read(noteId: string) {
    await api(`/api/v1/notifications/${noteId}/read`, { method: "POST" })
    await queryClient.invalidateQueries({ queryKey: ["notifications", id] })
  }
  return (
    <div className="grid gap-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="type-title text-plum">{t("c_updates")}</h1>
          <p className="type-lead mt-1 text-muted">{t("c_updatesLead")}</p>
        </div>
        {unread > 0 ? <span className="rounded-full bg-peach px-3 py-1 text-sm font-semibold text-ember-dark">{t("c_newCount", { count: unread })}</span> : null}
      </header>
      {notes.isLoading ? <LoadingLine /> : null}
      <ul className="grid gap-3">
        {(notes.data ?? []).map((note) => {
          const complaint = note.case_id ? complaints.get(note.case_id) : undefined
          return (
            <li key={note.id} className={cn("grid gap-3 rounded-civic-lg border bg-surface p-4 shadow-civic-sm sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:items-center", note.read_at ? "border-line" : "border-ember/40")}>
              <span className={cn("grid size-11 place-items-center rounded-full", note.read_at ? "bg-secondary text-muted" : "bg-peach text-ember")} aria-hidden="true"><BellRing className="size-5" /></span>
              <div className="min-w-0">
                <p className={cn("leading-snug", note.read_at ? "text-ink" : "font-semibold text-ink")}>{noticeText(t, note)}</p>
                <ListenButton id={`note-${note.id}`} text={noticeText(t, note)} className="mt-2 w-fit" />
                <p className="mt-1 text-sm text-muted">
                  <When value={note.created_at} />
                  {complaint ? <> · {complaint.description}</> : null}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {note.case_id ? <Link to={`${caseBase}/${note.case_id}`} className="inline-flex min-h-11 items-center gap-1.5 rounded-full bg-plum px-4 font-semibold text-white">{t("c_openComplaint")}<ArrowRight className="size-4" aria-hidden="true" /></Link> : null}
                {!note.read_at ? <button type="button" className="inline-flex min-h-11 items-center rounded-full border border-line px-4 font-semibold text-ink hover:bg-secondary" onClick={() => void read(note.id)}>{t("c_markRead")}</button> : null}
              </div>
            </li>
          )
        })}
      </ul>
      {notes.data?.length === 0 ? (
        <div className="grid justify-items-center gap-3 rounded-civic-xl border border-dashed border-interactive-border bg-surface/60 px-6 py-12 text-center">
          <BellRing className="size-10 text-interactive-border" aria-hidden="true" />
          <p className="max-w-sm text-muted">{t("c_noUpdates")}</p>
        </div>
      ) : null}
    </div>
  )
}
