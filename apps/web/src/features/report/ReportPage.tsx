import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Volume2, VolumeX, Building2, Users, Camera, CircleCheck, ClipboardCheck, LoaderCircle, LocateFixed, MapPin, MessageCircle, Send, Trash2, TriangleAlert } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import type { TFunction } from "i18next"
import { Link, useNavigate, useParams } from "react-router-dom"
import { ChatContainerContent, ChatContainerRoot, ChatContainerScrollAnchor } from "@/components/kit/chat-container"
import { Message, MessageContent } from "@/components/kit/message"
import { StepIndicator } from "@/components/watermelon/step-indicator"
import { cn } from "@/lib/utils"
import { useAuth } from "../../auth"
import { CategoryBadge, CategoryTiles, ListenButton, LoadingLine, SpeakOnce, useSpeechSource, VoiceComposer } from "../../components/civic"
import { codeLabel, control } from "../../components/form"
import { Button, CaptureList, Notice, RuleTrace } from "../../components/ui"
import { DependencyView } from "../graph/DependencyView"
import { PointPicker } from "../map/MapPage"
import type { Assessment, Capabilities, Consent, Conversation, Draft, EvidenceMeta, Job, Policy, Related, RoutingPreview } from "../../domain"
import { latestGranted, strings } from "../../domain"
import { currentInterfaceLanguage } from "../../i18n"
import { ApiError, api, apiBlob } from "../../services/api"
import { rememberKey } from "../../services/keys"
import { clearPendingEvidence, loadPendingEvidence, savePendingEvidence } from "../../services/pendingEvidence"
import { errorKey, humanThread, relativeTime, type ThreadMessage } from "./human"
import { sameReportKey } from "./sameReport"
import { answerToPlace, latestHelperTurn, useVoiceReplies, voiceSession } from "./voiceFirst"
import { startReport, takeQuickText } from "./start"

/** A failure in words people can act on; an unexpected server message is kept as a last resort. */
function failure(error: unknown, fallback: string, t: TFunction) {
  const key = errorKey(error)
  if (key !== "c_somethingWrong") return t(key)
  return error instanceof ApiError ? error.message || fallback : fallback
}

const APPROVAL_STORAGE = "nagarsuno.approval"

type ApprovalRecord = {
  workflow_id: string
  status: string
  draft_version?: number
  current_draft_version?: number
  stale?: boolean
  allowed_actions?: string[]
  interruption?: { type?: string; draft_version?: number; allowed_actions?: string[] }
}

function storeWorkflow(draftId: string, workflowId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(APPROVAL_STORAGE) ?? "{}")
    const map = parsed && typeof parsed === "object" ? { ...(parsed as Record<string, string>) } : {}
    map[draftId] = workflowId
    sessionStorage.setItem(APPROVAL_STORAGE, JSON.stringify(map))
  } catch { /* a later reload can start the approval again */ }
}

const STEP_ICONS = { what: MessageCircle, where: MapPin, check: ClipboardCheck, send: Send }

function useReportSteps() {
  const { t } = useTranslation()
  return [
    { id: "what", label: t("c_stepWhat"), icon: STEP_ICONS.what },
    { id: "where", label: t("c_stepWhere"), icon: STEP_ICONS.where },
    { id: "check", label: t("c_stepCheck"), icon: STEP_ICONS.check },
    { id: "send", label: t("c_stepSend"), icon: STEP_ICONS.send },
  ]
}

/** /app/report — starts a conversation straight away; nothing to choose first. */
export function ReportStart() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const [error, setError] = useState("")
  const started = useRef(false)
  useEffect(() => {
    if (started.current) return
    started.current = true
    startReport({ language: currentInterfaceLanguage(i18n.resolvedLanguage ?? i18n.language) })
      .then((id) => navigate(`/app/report/${id}`, { replace: true }))
      .catch((caught) => setError(failure(caught, t("c_somethingWrong"), t)))
  }, [i18n.language, i18n.resolvedLanguage, navigate, t])
  return (
    <div className="mx-auto grid max-w-xl gap-4 pt-10">
      {error ? <Notice>{error}</Notice> : <LoadingLine />}
      {error ? <button type="button" className="inline-flex min-h-12 w-fit items-center rounded-full bg-plum px-6 font-semibold text-white" onClick={() => window.location.reload()}>{t("c_tryAgain")}</button> : null}
    </div>
  )
}

function stepFor(data: Conversation, draft?: Draft) {
  if (data.case_id) return 3
  if (draft && draft.confirmed_version === draft.version) return 3
  if (data.draft_id) return 2
  const pending = data.clarification?.field || data.state.pending
  return pending === "location" ? 1 : 0
}

export function ReportPage() {
  const { conversationId = "" } = useParams()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const userId = useAuth((state) => state.principal?.id)
  const steps = useReportSteps()
  const conversation = useQuery({ queryKey: ["conversation", conversationId], queryFn: () => api<Conversation>(`/api/v1/conversations/${conversationId}`) })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const data = conversation.data
  const draft = useQuery({ queryKey: ["draft", data?.draft_id], enabled: Boolean(data?.draft_id), queryFn: () => api<Draft>(`/api/v1/complaint-drafts/${data?.draft_id}`) })
  const [answer, setAnswer] = useState("")
  const [error, setError] = useState("")
  const [sending, setSending] = useState(false)
  const [photoNote, setPhotoNote] = useState("")
  const photoInput = useRef<HTMLInputElement>(null)
  const autoSent = useRef(false)
  const [voiceOn, setVoiceOn] = useVoiceReplies()
  const speechSource = useSpeechSource()
  const [listenToken, setListenToken] = useState(0)
  // After "No, that is not the place", ask for the place in the usual way.
  const [placeRejected, setPlaceRejected] = useState(false)
  const pending = data?.clarification?.field || data?.state.pending
  const categories = capabilities.data?.intake.categories ?? []
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] })
  }
  async function send(content: string) {
    if (!data || !content.trim()) return
    setError("")
    setSending(true)
    const key = rememberKey(sessionStorage, `message:${data.id}:${data.revision}:${content}`)
    try {
      await api(`/api/v1/conversations/${data.id}/messages`, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ content, expected_revision: data.revision }) })
      setAnswer("")
      setPlaceRejected(false)
      await refresh()
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) await refresh()
      setError(failure(caught, t("conflict"), t))
    } finally {
      setSending(false)
    }
  }
  // The words typed (or spoken) on Home/Landing become the first message.
  useEffect(() => {
    if (!data || autoSent.current || data.draft_id || data.revision !== 0) return
    autoSent.current = true
    const quick = takeQuickText(data.id)
    if (quick) void send(quick)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data])
  async function attachPhoto(file: File | null) {
    if (!file) return
    try {
      await savePendingEvidence(file)
      setPhotoNote(file.name)
    } catch (caught) {
      setError(failure(caught, t("c_somethingWrong"), t))
    }
  }

  if (!data) return conversation.isError ? <Notice>{t("c_somethingWrong")}</Notice> : <LoadingLine />
  const current = stepFor(data, draft.data)
  // A place the citizen already said is offered back instead of asked from scratch.
  const heardPlace = pending === "location" && !placeRejected ? data.state.heard_location : undefined
  /** Typed or spoken: a yes/no to "Is that the place?" is understood, not saved as the place. */
  function submitAnswer(text: string) {
    if (!heardPlace) { void send(text); return }
    const reply = answerToPlace(text)
    if (reply.kind === "yes") void send(heardPlace)
    else if (reply.kind === "place") void send(reply.place)
    else { setAnswer(""); setPlaceRejected(true) }
  }
  const question = heardPlace
    ? t("c_q_locationHeard", { place: heardPlace })
    : pending ? t(`c_q_${pending}`, { defaultValue: data.clarification?.question || data.state.question || "" }) : ""
  const knownCategory = data.state.category && categories.includes(data.state.category) ? data.state.category : undefined
  const told: ThreadMessage[] = humanThread(data.messages ?? [], {
    category: knownCategory,
    inferred: Boolean(data.state.category_inferred),
    words: {
      intro: t("c_helperIntro"),
      care: (category) => t(`c_care_${category}`, { defaultValue: t("c_care_other") }),
      danger: t("c_care_danger"),
      understood: (category) => t("c_gotCategory", { category: codeLabel(t, "category", category) }),
    },
  })
  // A person would not ask "where?" and then "is it here?"; the heard place replaces the generic question.
  const thread = (heardPlace || placeRejected) && told.at(-1)?.role === "assistant" ? [...told.slice(0, -1), { role: "assistant", content: question }] : told
  // Voice-first: say each new helper turn aloud; if the person was talking, listen again after it.
  const helperTurn = data.case_id ? "" : latestHelperTurn(thread)
  const canAnswer = !data.draft_id && Boolean(pending) && pending !== "review"
  const helperTurnKey = `${data.id}:${thread.length}:${data.revision}:${placeRejected}:${Boolean(data.draft_id)}`
  return (
    <div className="mx-auto grid w-full max-w-5xl gap-6">
      <header className="grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="type-title text-plum">{t("c_reportProgress")}</h1>
          <button type="button" onClick={() => setVoiceOn(!voiceOn)} aria-pressed={voiceOn} className={cn("inline-flex min-h-11 items-center gap-2 rounded-full border px-4 font-semibold transition", voiceOn ? "border-ember/40 bg-peach text-ember-dark" : "border-line bg-surface text-muted")}>
            {voiceOn ? <Volume2 className="size-5" aria-hidden="true" /> : <VolumeX className="size-5" aria-hidden="true" />}
            {t("c_voiceReplies")}: {voiceOn ? t("c_on") : t("c_off")}
          </button>
        </div>
        {voiceOn && speechSource === "none" ? <p role="status" className="rounded-civic-lg bg-peach px-4 py-3 font-semibold text-ember-dark">{t("c_noVoiceForLanguage")}</p> : null}
        <StepIndicator steps={steps} current={current} label={t("c_reportProgress")} />
      </header>

      <div className={cn("grid gap-6", data.draft_id ? "lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] lg:items-start" : "")}>
        <section className={cn("grid gap-4", data.draft_id ? "order-2 lg:order-1" : "")} aria-label={t("c_reportProgress")}>
          <ChatContainerRoot className={cn("rounded-civic-xl border border-line bg-surface shadow-civic-sm", data.draft_id ? "max-h-[28rem]" : "max-h-[50vh] min-h-40")}>
            <ChatContainerContent className="gap-4 p-4 sm:p-5" aria-live="polite">
              {thread.map((message, index) => {
                const mine = message.role !== "assistant"
                const content = mine && categories.includes(message.content) ? codeLabel(t, "category", message.content) : message.content
                // Consecutive helper lines read as one turn: the name on the first, the face and one Listen on the last.
                const firstOfTurn = thread[index - 1]?.role !== message.role
                const lastOfTurn = thread[index + 1]?.role !== message.role
                let start = index
                while (!mine && start > 0 && thread[start - 1].role === "assistant") start -= 1
                const turnText = thread.slice(start, index + 1).map((line) => line.content).join(" ")
                return (
                  <Message key={`${message.role}-${index}`} className={cn("items-end", mine ? "flex-row-reverse" : "", !firstOfTurn ? "-mt-2.5" : "")}>
                    {mine ? (
                      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-plum text-sm font-semibold text-white" aria-hidden="true">{t("c_you").slice(0, 1)}</span>
                    ) : lastOfTurn ? <HelperFace /> : <span className="size-9 shrink-0" aria-hidden="true" />}
                    <div className={cn("grid max-w-[85%] gap-1.5", mine ? "justify-items-end" : "")}>
                      {!mine && firstOfTurn ? <span className="text-sm font-semibold text-muted">{t("c_helperName")}</span> : null}
                      <span className="sr-only">{mine ? t("c_you") : t("c_helperName")}:</span>
                      <MessageContent className={cn("rounded-3xl px-4 py-2.5 text-[1.0625rem] leading-relaxed", mine ? "rounded-br-lg bg-plum text-white" : "bg-secondary text-ink", !mine && lastOfTurn ? "rounded-bl-lg" : "")}>{content}</MessageContent>
                      {!mine && lastOfTurn ? <ListenButton id={`m-${index}`} text={turnText} className="w-fit" /> : null}
                    </div>
                  </Message>
                )
              })}
              {sending ? (
                <Message className="items-end">
                  <HelperFace />
                  <MessageContent className="rounded-3xl rounded-bl-lg bg-secondary px-4 py-3.5" role="status">
                    <span className="sr-only">{t("c_helperTyping")}</span>
                    <span className="flex items-center gap-1.5" aria-hidden="true">
                      {[0, 1, 2].map((dot) => <span key={dot} className="size-2 rounded-full bg-muted motion-safe:animate-bounce" style={{ animationDelay: `${dot * 150}ms` }} />)}
                    </span>
                  </MessageContent>
                </Message>
              ) : null}
              <ChatContainerScrollAnchor />
              <SpeakOnce
                text={helperTurn}
                turnKey={helperTurnKey}
                enabled={voiceOn}
                // Listen again only after the newest question, and not while an answer is still being sent:
                // otherwise the greeting ends while the first sentence is saving, and the next answer is lost.
                onSpoken={(spokenKey) => { if (voiceSession.spoken && canAnswer && !sending && spokenKey === helperTurnKey) setListenToken((count) => count + 1) }}
              />
            </ChatContainerContent>
          </ChatContainerRoot>

          {data.case_id ? (
            <p className="flex flex-wrap items-center gap-2 rounded-civic-lg bg-sage px-4 py-3 font-semibold text-forest">
              <CircleCheck className="size-5" aria-hidden="true" />{t("c_sent")}
              <Link className="underline" to={`/app/complaints/${data.case_id}`}>{t("c_openComplaint")}</Link>
            </p>
          ) : null}

          {!data.draft_id ? (
            <form className="dusk-deep grain grid gap-4 rounded-[2rem] border border-white/10 p-4 shadow-civic-lg sm:p-6" onSubmit={(event) => { event.preventDefault(); submitAnswer(answer) }}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <p className="type-card text-[#fff6ec]">{question}</p>
                <ListenButton id="question" text={question} tone="dark" />
              </div>
              {heardPlace ? (
                <div className="grid gap-2">
                  <button type="button" disabled={sending} onClick={() => { voiceSession.spoken = false; void send(heardPlace) }} className="inline-flex min-h-12 w-fit items-center gap-2 rounded-full bg-[#fff6ec] px-6 font-semibold text-plum shadow-civic-sm disabled:opacity-40">
                    <MapPin className="size-5" aria-hidden="true" />{t("c_yesThatPlace")}
                  </button>
                  <p className="text-[#fbe9da]">{t("c_orTypePlace")}</p>
                </div>
              ) : null}
              {pending === "category" ? (
                <VoiceComposer
                  voiceOnly
                  value=""
                  onChange={() => undefined}
                  onSubmit={() => undefined}
                  onVoiceSubmit={submitAnswer}
                  listenToken={listenToken}
                  label={t("yourAnswer")}
                  placeholder=""
                  serverVoice={Boolean(capabilities.data?.voice.live_voice.available)}
                  policyVersion={policy.data?.version}
                  busy={sending}
                  onError={setError}
                  tone="dark"
                />
              ) : null}
              {pending === "category" ? (
                <div className="rounded-civic-lg bg-surface p-3 sm:p-4">
                  <CategoryTiles categories={categories} value={answer} onChange={setAnswer} legend={t("c_q_category")} />
                  <div className="mt-4 flex justify-end">
                    <button type="submit" disabled={!answer || sending} aria-label={t("sendAnswer")} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-plum px-6 font-semibold text-white disabled:opacity-40">
                      {sending ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <Send className="size-5" aria-hidden="true" />}{t("c_send")}
                    </button>
                  </div>
                </div>
              ) : (
                <VoiceComposer
                  value={answer}
                  onChange={setAnswer}
                  onSubmit={() => submitAnswer(answer)}
                  onVoiceSubmit={submitAnswer}
                  listenToken={listenToken}
                  label={t("yourAnswer")}
                  placeholder={t("c_typeOrSpeak")}
                  serverVoice={Boolean(capabilities.data?.voice.live_voice.available)}
                  policyVersion={policy.data?.version}
                  busy={sending}
                  onError={setError}
                  onPhoto={imageAccept ? () => photoInput.current?.click() : undefined}
                />
              )}
              <input ref={photoInput} className="sr-only" type="file" accept={imageAccept} capture="environment" tabIndex={-1} aria-hidden="true" onChange={(event) => void attachPhoto(event.target.files?.[0] ?? null)} />
              {photoNote ? <p className="flex items-center gap-2 text-sm text-[#fbe9da]"><Camera className="size-4" aria-hidden="true" />{t("pendingEvidenceSaved")}</p> : null}
            </form>
          ) : null}
          <Notice>{error}</Notice>
        </section>

        {data.draft_id ? (
          <div className="order-1 lg:order-2">
            <DraftPanel draftId={data.draft_id} userId={userId} voiceOn={voiceOn} onSubmitted={(caseId) => navigate(`/app/complaints/${caseId}`, { state: { justSent: true } })} />
          </div>
        ) : null}
      </div>
    </div>
  )
}

/** Sahayak's face: a friendly, simple drawing instead of a letter, so the helper reads as someone talking. */
function HelperFace() {
  return (
    <span className="dusk-gradient grain grid size-9 shrink-0 place-items-center rounded-full text-white" aria-hidden="true">
      <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
        <circle cx="8.5" cy="10" r="1.1" fill="currentColor" stroke="none" />
        <circle cx="15.5" cy="10" r="1.1" fill="currentColor" stroke="none" />
        <path d="M7.5 14.5c1.2 1.6 2.7 2.4 4.5 2.4s3.3-.8 4.5-2.4" />
      </svg>
    </span>
  )
}

function DraftPanel({ draftId, userId, voiceOn = false, onSubmitted }: { draftId: string; userId?: string; voiceOn?: boolean; onSubmitted: (caseId: string) => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const draft = useQuery({ queryKey: ["draft", draftId], queryFn: () => api<Draft>(`/api/v1/complaint-drafts/${draftId}`) })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [form, setForm] = useState<Draft | null>(null)
  const formRef = useRef<Draft | null>(null)
  const [error, setError] = useState("")
  const [locating, setLocating] = useState(false)
  const [editingCategory, setEditingCategory] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [voiceStep, setVoiceStep] = useState<"idle" | "askLocation" | "tapMap" | "askSame" | "askSend" | "declined">("idle")
  const [voiceTurn, setVoiceTurn] = useState(0)
  const [voiceRetry, setVoiceRetry] = useState(false)
  const [voiceListen, setVoiceListen] = useState(0)
  const [sending, setSending] = useState(false)
  // "Has someone reported this already?": the earlier report the citizen said is the same, and which one they answered.
  const [sameAs, setSameAs] = useState<string | null>(null)
  const [sameAnswered, setSameAnswered] = useState<string | null>(null)
  const [photoCheckDeclined, setPhotoCheckDeclined] = useState(false)
  const { i18n } = useTranslation()
  const principalId = useAuth((state) => state.principal?.id)
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const consents = useQuery({ queryKey: ["consents", principalId], queryFn: () => api<Consent[]>("/api/v1/users/me/consents"), enabled: Boolean(principalId) })
  const pinned = draft.data
  const related = useQuery({
    queryKey: relatedKey(draftId, pinned),
    enabled: pinned?.latitude != null && pinned?.longitude != null,
    queryFn: () => api<Related>(`/api/v1/complaint-drafts/${draftId}/related-issues`),
  })
  // Fields the citizen changed locally since the last save. When the server
  // copy moves on (a photo upload bumps the version) those edits are kept on
  // top of it instead of being silently thrown away.
  const dirty = useRef(new Set<keyof Draft>())
  useEffect(() => {
    if (!draft.data || form?.version === draft.data.version) return
    const fresh = draft.data
    setForm((previous) => {
      if (!previous || dirty.current.size === 0) return fresh
      const kept: Partial<Draft> = {}
      for (const key of dirty.current) (kept as Record<string, unknown>)[key] = previous[key]
      const next = { ...fresh, ...kept }
      formRef.current = next
      return next
    })
  }, [draft.data, form?.version])
  const current = form ?? draft.data
  formRef.current = current ?? null
  const saved = draft.data
  const unsaved = Boolean(saved && form && (form.category !== saved.category || form.description !== saved.description || form.location !== saved.location || form.latitude !== saved.latitude || form.longitude !== saved.longitude || form.location_source !== saved.location_source || form.location_uncertainty_m !== saved.location_uncertainty_m || form.public_issue !== saved.public_issue))
  if (!current) return <LoadingLine />
  const missingMapPoint = current.latitude == null || current.longitude == null || !current.location_source
  const locationSources = capabilities.data?.intake.location_sources ?? []
  const agencies = [...new Set((current.routing_preview?.candidates ?? []).map((candidate) => candidate.agency))]
  const likely = related.data?.likely_same ?? null
  const sameQuestion = likely ? t(sameReportKey(likely), { when: relativeTime(likely.reported_at, i18n.resolvedLanguage ?? "en"), problem: t(`c_cathint_${likely.category}`, { defaultValue: codeLabel(t, "category", likely.category) }) }) : ""
  // The check needs the citizen's consent for each purpose the server lists (photo, and the text model when Foundry judges).
  const sameCheck = capabilities.data?.semantic_matching?.same_report
  const missingConsents = consents.data === undefined ? [] : (sameCheck?.requires_consent ?? []).filter((purpose) => !latestGranted(consents.data!, purpose))
  const photoCheckOffered = Boolean(sameCheck?.available) && (saved?.evidence_ids.length ?? 0) > 0 && missingConsents.length > 0 && !photoCheckDeclined
  async function allowPhotoCheck() {
    if (!policy.data) return
    for (const purpose of missingConsents) {
      await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose, granted: true, policy_version: policy.data.version }) }).catch(() => undefined)
    }
    await queryClient.invalidateQueries({ queryKey: ["consents", principalId] })
    await queryClient.invalidateQueries({ queryKey: ["related", draftId] })
  }
  function answerSame(same: boolean) {
    if (!likely) return
    setSameAnswered(likely.issue_id)
    setSameAs(same ? likely.issue_id : null)
  }
  /** After the pin, ask about a likely earlier report before asking to send. */
  async function askSameOrSend(record: Draft | null) {
    let match = likely
    if (record && record.latitude != null) {
      const result = await api<Related>(`/api/v1/complaint-drafts/${draftId}/related-issues`).catch(() => null)
      if (result) queryClient.setQueryData(relatedKey(draftId, record), result)
      match = result?.likely_same ?? null
    }
    setVoiceStep(match && sameAnswered !== match.issue_id ? "askSame" : "askSend")
  }
  function update(patch: Partial<Draft>) {
    for (const key of Object.keys(patch) as (keyof Draft)[]) dirty.current.add(key)
    const next = { ...current!, ...patch }
    formRef.current = next
    setForm(next)
    setConfirming(false)
  }
  /** A map pin is saved at once: people should never lose where the problem is. */
  function placePin(patch: Pick<Draft, "latitude" | "longitude" | "location_source" | "location_uncertainty_m">) {
    const next = { ...current!, ...patch }
    for (const key of Object.keys(patch) as (keyof Draft)[]) dirty.current.add(key)
    formRef.current = next
    setForm(next)
    setConfirming(false)
    return save(next)
  }
  function pick(latitude: number, longitude: number) {
    placePin({ latitude, longitude, location_source: locationSources.includes("user_selected") ? "user_selected" : current!.location_source ?? "manual", location_uncertainty_m: null })
  }
  /** `onDone` hears whether the pin was placed and saved (used by the voice dialog). */
  function locate(onDone?: (saved: Draft | null) => void) {
    setError("")
    if (!navigator.geolocation) { setError(t("c_locationDenied")); onDone?.(null); return }
    setLocating(true)
    navigator.geolocation.getCurrentPosition((position) => {
      setLocating(false)
      void placePin({ latitude: position.coords.latitude, longitude: position.coords.longitude, location_source: locationSources.includes("gps") ? "gps" : "user_selected", location_uncertainty_m: position.coords.accuracy })
        .then((record) => onDone?.(record))
    }, () => { setLocating(false); setError(t("c_locationDenied")); onDone?.(null) }, { enableHighAccuracy: true, timeout: 15000 })
  }
  // Voice dialog on the review screen, after the read-back: pin by voice, then send by voice.
  const asking = voiceStep === "askLocation" || voiceStep === "askSame" || voiceStep === "askSend"
  const dialogKey = `${draftId}:${voiceStep}:${voiceTurn}`
  const voiceQuestion = { idle: "", askLocation: t("c_vq_location"), tapMap: t("c_vq_tapMap"), askSame: `${sameQuestion} ${t("c_vq_sayYesNo")}`, askSend: t("c_vq_send"), declined: t("c_vq_changeOk") }[voiceStep]
  function afterReadBack() {
    if (!voiceSession.spoken) return
    if (missingMapPoint) setVoiceStep("askLocation")
    else void askSameOrSend(saved ?? null)
  }
  function voiceAnswer(text: string) {
    const reply = answerToPlace(text)
    if (reply.kind === "place") { setVoiceRetry(true); setVoiceTurn((count) => count + 1); return }
    setVoiceRetry(false)
    if (voiceStep === "askLocation") {
      if (reply.kind === "no") { setVoiceStep("tapMap"); return }
      setVoiceStep("idle")
      locate((record) => { if (record) void askSameOrSend(record) })
    } else if (voiceStep === "askSame") {
      answerSame(reply.kind === "yes")
      setVoiceStep("askSend")
    } else if (voiceStep === "askSend") {
      if (reply.kind === "no") { setVoiceStep("declined"); return }
      // A spoken yes after hearing the full read-back is the citizen's explicit approval.
      setVoiceStep("idle")
      void approveAndSend()
    }
  }
  function changed(next: Draft, baseline: Draft) {
    return (
      next.category !== baseline.category
      || next.description !== baseline.description
      || next.location !== baseline.location
      || next.latitude !== baseline.latitude
      || next.longitude !== baseline.longitude
      || next.location_source !== baseline.location_source
      || next.location_uncertainty_m !== baseline.location_uncertainty_m
      || next.public_issue !== baseline.public_issue
    )
  }
  async function save(next: Draft | null = form): Promise<Draft | null> {
    const desired = next ?? formRef.current ?? form ?? current ?? null
    if (!desired) return saved ?? null
    if (saved && !changed(desired, saved)) return saved ?? null
    setError("")
    try {
      await api(`/api/v1/complaint-drafts/${draftId}`, { method: "PATCH", body: JSON.stringify({ category: desired.category, description: desired.description, location: desired.location, latitude: desired.latitude, longitude: desired.longitude, location_source: desired.location_source, location_uncertainty_m: desired.location_uncertainty_m, public_issue: desired.public_issue }) })
      const fresh = await api<Draft>(`/api/v1/complaint-drafts/${draftId}`)
      dirty.current.clear()
      queryClient.setQueryData(["draft", draftId], fresh)
      formRef.current = fresh
      setForm(fresh)
      return fresh
    } catch (caught) {
      setError(failure(caught, t("conflict"), t))
      return null
    }
  }
  /** The citizen's explicit approval: review → "Yes, send" → approve exact version → submit. */
  async function approveAndSend() {
    setSending(true)
    setError("")
    try {
      const record = await save()
      if (!record) return
      let confirmed = record
      if (record.confirmed_version !== record.version) {
        const workflow = await api<ApprovalRecord>(`/api/v1/complaint-drafts/${draftId}/approval-workflows?version=${record.version}`, { method: "POST" })
        storeWorkflow(draftId, workflow.workflow_id)
        const version = workflow.interruption?.draft_version ?? workflow.draft_version ?? record.version
        await api<ApprovalRecord>(`/api/v1/approval-workflows/${workflow.workflow_id}/resume`, { method: "POST", body: JSON.stringify({ action: "approve", draft_version: version }) })
        confirmed = await api<Draft>(`/api/v1/complaint-drafts/${draftId}`)
        queryClient.setQueryData(["draft", draftId], confirmed)
      }
      const key = rememberKey(sessionStorage, `case:${confirmed.id}:${confirmed.version}`)
      const created = await api<{ id: string }>("/api/v1/cases", { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ draft_id: confirmed.id, same_as_issue_id: sameAs ?? undefined }) })
      await queryClient.invalidateQueries({ queryKey: ["cases-overview"] })
      onSubmitted(created.id)
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) setError(t("staleApproval"))
      else setError(failure(caught, t("conflict"), t))
    } finally {
      setSending(false)
    }
  }
  return (
    <section className="grid gap-5 rounded-[2rem] border border-line bg-surface p-5 shadow-civic-md sm:p-7" aria-labelledby="review-title">
      <div>
        <h2 id="review-title" className="type-section text-plum">{t("c_reviewTitle")}</h2>
        <p className="mt-1 text-muted">{t("c_reviewLead")}</p>
      </div>

      {saved?.location ? (() => {
        const understood = t("c_readBack", { problem: t(`c_cathint_${saved.category}`, { defaultValue: codeLabel(t, "category", saved.category) }), place: saved.location })
        const spoken = `${t("c_readBackTitle")}. ${understood} ${t("c_readBackAsk")}`
        return (
          <section className="grid gap-2 rounded-civic-lg bg-peach/60 p-4" aria-labelledby="read-back-title">
            <SpeakOnce text={spoken} turnKey={draftId} enabled={voiceOn} onSpoken={afterReadBack} />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="read-back-title" className="type-label text-plum">{t("c_readBackTitle")}</h3>
              <ListenButton id="read-back" text={spoken} />
            </div>
            <p className="text-[1.0625rem] font-semibold leading-relaxed text-ink">{understood}</p>
            <p className="text-muted">{t("c_readBackAsk")}</p>
          </section>
        )
      })() : null}

      {voiceStep !== "idle" ? (
        <section className="dusk-deep grain grid gap-3 rounded-civic-lg p-4 text-[#fff6ec]" aria-live="polite">
          <SpeakOnce
            text={voiceRetry ? `${t("c_vq_yesNo")} ${voiceQuestion}` : voiceQuestion}
            turnKey={dialogKey}
            enabled={voiceOn}
            onSpoken={(spokenKey) => { if (asking && spokenKey === dialogKey) setVoiceListen((count) => count + 1) }}
          />
          <p className="type-card">{voiceRetry ? `${t("c_vq_yesNo")} ${voiceQuestion}` : voiceQuestion}</p>
          {asking ? (
            <VoiceComposer
              voiceOnly
              value=""
              onChange={() => undefined}
              onSubmit={() => undefined}
              onVoiceSubmit={voiceAnswer}
              listenToken={voiceListen}
              label={t("yourAnswer")}
              placeholder=""
              serverVoice={Boolean(capabilities.data?.voice.live_voice.available)}
              busy={sending || locating}
              onError={setError}
              tone="dark"
            />
          ) : null}
        </section>
      ) : null}

      <div className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="type-label">{t("c_problem")}</span>
          <button type="button" className="min-h-10 rounded-full px-3 text-sm font-semibold text-ember hover:bg-peach" onClick={() => setEditingCategory((open) => !open)} aria-expanded={editingCategory}>{t("c_change")}</button>
        </div>
        {editingCategory ? (
          <CategoryTiles name="draft-category" categories={capabilities.data?.intake.categories ?? [current.category]} value={current.category} onChange={(category) => { update({ category }); setEditingCategory(false) }} legend={t("c_q_category")} />
        ) : <div><CategoryBadge category={current.category} className="min-h-10 px-4 text-base" /></div>}
      </div>

      <label className="grid gap-2">
        <span className="type-label">{t("c_whatHappened")}</span>
        <textarea className={`${control} min-h-28 py-3 text-[1.0625rem] leading-relaxed`} value={current.description} onChange={(event) => update({ description: event.target.value })} />
      </label>

      <div className="grid gap-3">
        <label className="grid gap-2">
          <span className="type-label">{t("c_placeName")}</span>
          <input className={`${control} text-[1.0625rem]`} value={current.location} onChange={(event) => update({ location: event.target.value })} />
        </label>
        <div className="grid gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="type-label">{t("c_mapPin")}</span>
            {missingMapPoint ? null : <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-forest"><CircleCheck className="size-4" aria-hidden="true" />{t("c_locationSet")}</span>}
          </div>
          <p className="text-sm text-muted">{t("c_mapPinHint")}</p>
          <button type="button" onClick={() => locate()} disabled={locating} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-peach px-5 font-semibold text-ember-dark hover:bg-[#f8d6c0]">
            {locating ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <LocateFixed className="size-5" aria-hidden="true" />}
            {locating ? t("c_locating") : t("c_useMyLocation")}
          </button>
          <div className="overflow-hidden rounded-civic-lg border border-line">
            <PointPicker latitude={current.latitude} longitude={current.longitude} onPick={pick} />
          </div>
          {missingMapPoint ? <p className="flex items-start gap-2 rounded-2xl bg-[#fdf3e7] px-3.5 py-2.5 text-sm font-semibold text-warning"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />{t("c_locationMissing")}</p> : null}
        </div>
      </div>

      <PhotoSection draftId={draftId} evidenceIds={current.evidence_ids} description={current.description} onChanged={() => void queryClient.invalidateQueries({ queryKey: ["draft", draftId] })} />

      {photoCheckOffered ? (
        <section className="grid gap-3 rounded-civic-lg bg-secondary p-4" aria-labelledby="photo-check-title">
          <h3 id="photo-check-title" className="type-card text-plum">{t("c_same_checkTitle")}</h3>
          <p className="text-sm leading-relaxed text-muted">{t("c_same_checkBody")}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={!policy.data} onClick={() => void allowPhotoCheck()} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-plum px-5 font-semibold text-white">{t("c_same_checkYes")}</button>
            <button type="button" onClick={() => setPhotoCheckDeclined(true)} className="inline-flex min-h-12 items-center justify-center rounded-full border border-line px-5 font-semibold text-ink">{t("c_same_checkNo")}</button>
          </div>
        </section>
      ) : null}

      {likely && voiceStep !== "askSame" && !(sameAnswered === likely.issue_id && !sameAs) ? (
        <section className="grid gap-3 rounded-civic-lg border-2 border-ember/40 bg-peach/50 p-4" aria-labelledby="same-title">
          <div className="flex items-start gap-3">
            <Users className="mt-0.5 size-6 shrink-0 text-ember" aria-hidden="true" />
            <h3 id="same-title" className="type-card text-plum">{t("c_same_title")}</h3>
          </div>
          {sameAs === likely.issue_id ? (
            <>
              <p className="flex items-start gap-2 font-semibold text-forest"><CircleCheck className="mt-0.5 size-5 shrink-0" aria-hidden="true" />{t("c_same_joined")}</p>
              <button type="button" onClick={() => { setSameAs(null); setSameAnswered(null) }} className="min-h-10 w-fit rounded-full px-3 text-sm font-semibold text-ember hover:bg-peach">{t("c_same_undo")}</button>
            </>
          ) : (
            <>
              <SpeakOnce text={sameQuestion} turnKey={`same:${likely.issue_id}`} enabled={voiceOn && !voiceSession.spoken} />
              <p className="text-[1.0625rem] leading-relaxed text-ink">{sameQuestion}</p>
              <div><ListenButton id="same-question" text={sameQuestion} /></div>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => answerSame(true)} className="inline-flex min-h-12 flex-1 items-center justify-center rounded-full bg-ember px-5 font-semibold text-white">{t("c_same_yes")}</button>
                <button type="button" onClick={() => answerSame(false)} className="inline-flex min-h-12 flex-1 items-center justify-center rounded-full border border-line bg-surface px-5 font-semibold text-ink">{t("c_same_no")}</button>
              </div>
            </>
          )}
        </section>
      ) : null}

      {agencies.length > 0 ? (
        <div className="grid gap-2 rounded-civic-lg bg-secondary p-4">
          <span className="type-label">{t("c_whoActs")}</span>
          <ul className="grid gap-1.5">
            {agencies.map((agency) => <li key={agency} className="flex items-start gap-2 font-semibold text-ink"><Building2 className="mt-0.5 size-5 shrink-0 text-ember" aria-hidden="true" />{agency}</li>)}
          </ul>
          <p className="text-sm text-muted">{t("c_whoActsHint")}</p>
        </div>
      ) : null}

      <label className="flex min-h-11 items-start gap-3 rounded-2xl px-1 py-1">
        <input type="checkbox" className="mt-1 size-5 accent-[var(--color-ember)]" checked={current.public_issue} onChange={(event) => update({ public_issue: event.target.checked })} />
        <span>{t("c_shareMap")}</span>
      </label>

      <details className="rounded-civic-lg border border-line px-4 py-3">
        <summary className="min-h-10 cursor-pointer content-center font-semibold text-ink">{t("c_moreOptions")}</summary>
        <AdvancedDraft draft={current} saved={saved} update={update} userId={userId} />
      </details>

      {unsaved ? <p className="text-sm font-semibold text-warning">{t("c_unsaved")}</p> : null}
      <Notice>{error}</Notice>

      <div className="sticky bottom-20 z-10 grid gap-3 rounded-civic-lg border border-line bg-surface/95 p-3 shadow-civic-md backdrop-blur md:bottom-4">
        {confirming && likely && sameAnswered !== likely.issue_id ? (
          // Asked before sending, so nobody sends past the question without seeing it.
          <>
            <div>
              <p className="type-card text-plum">{t("c_same_title")}</p>
              <p className="text-sm text-muted">{sameQuestion}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => answerSame(true)} className="inline-flex min-h-12 flex-1 items-center justify-center rounded-full bg-ember px-5 font-semibold text-white">{t("c_same_yes")}</button>
              <button type="button" onClick={() => answerSame(false)} className="inline-flex min-h-12 flex-1 items-center justify-center rounded-full border border-line px-5 font-semibold text-ink">{t("c_same_no")}</button>
            </div>
          </>
        ) : confirming ? (
          <>
            <div>
              <p className="type-card text-plum">{t("c_confirmTitle")}</p>
              <p className="text-sm text-muted">{t("c_confirmLead")} {t("c_notSentGov")}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={sending} onClick={() => void approveAndSend()} className="inline-flex min-h-12 flex-1 items-center justify-center gap-2 rounded-full bg-ember px-6 font-semibold text-white">
                {sending ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <Send className="size-5" aria-hidden="true" />}
                {sending ? t("c_sending") : t("c_yesSend")}
              </button>
              <button type="button" disabled={sending} onClick={() => setConfirming(false)} className="inline-flex min-h-12 items-center justify-center rounded-full border border-line px-5 font-semibold text-ink">{t("c_changeSomething")}</button>
            </div>
          </>
        ) : (
          <div className="flex flex-wrap gap-2">
            {unsaved ? <button type="button" onClick={() => void save()} className="inline-flex min-h-12 items-center justify-center rounded-full border border-line px-5 font-semibold text-ink">{t("c_saveChanges")}</button> : null}
            <button type="button" disabled={missingMapPoint || sending} onClick={() => setConfirming(true)} className="inline-flex min-h-12 flex-1 items-center justify-center gap-2 rounded-full bg-plum px-6 font-semibold text-white disabled:opacity-40">
              <Send className="size-5" aria-hidden="true" />{t("c_sendComplaint")}
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

function AdvancedDraft({ draft, saved, update, userId }: { draft: Draft; saved?: Draft; update: (patch: Partial<Draft>) => void; userId?: string }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [typed, setTyped] = useState<{ latitude?: string; longitude?: string }>({})
  useEffect(() => {
    setTyped((previous) => {
      const next = { ...previous }
      if (next.latitude != null && draft.latitude != null && next.latitude === String(draft.latitude)) delete next.latitude
      if (next.longitude != null && draft.longitude != null && next.longitude === String(draft.longitude)) delete next.longitude
      return next
    })
  }, [draft.latitude, draft.longitude])
  void userId
  function coordinate(field: "latitude" | "longitude", text: string) {
    setTyped((value) => ({ ...value, [field]: text }))
    if (text.trim() === "") { update({ [field]: null }); return }
    const value = Number(text)
    if (Number.isFinite(value)) update({ [field]: value, location_source: (capabilities.data?.intake.location_sources ?? []).includes("manual") ? "manual" : draft.location_source, location_uncertainty_m: null })
  }
  return (
    <div className="mt-3 grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1"><span className="text-sm text-muted">{t("latitude")}</span><input className={control} inputMode="decimal" value={typed.latitude ?? (draft.latitude == null ? "" : String(draft.latitude))} onChange={(event) => coordinate("latitude", event.target.value)} /></label>
        <label className="grid gap-1"><span className="text-sm text-muted">{t("longitude")}</span><input className={control} inputMode="decimal" value={typed.longitude ?? (draft.longitude == null ? "" : String(draft.longitude))} onChange={(event) => coordinate("longitude", event.target.value)} /></label>
      </div>
      <label className="grid gap-1">
        <span className="text-sm text-muted">{t("locationSource")}</span>
        <select className={control} value={draft.location_source ?? ""} onChange={(event) => update({ location_source: event.target.value || null })}>
          <option value="" />
          {(capabilities.data?.intake.location_sources ?? []).map((source) => <option key={source} value={source}>{codeLabel(t, "location", source)}</option>)}
        </select>
      </label>
      <p className="text-sm text-muted">{t("draftVersion")} {draft.version} · {saved && saved.confirmed_version === saved.version ? t("confirmed") : t("notConfirmed")}</p>
      {draft.evidence_ids.map((evidenceId) => <EvidenceCard key={evidenceId} evidenceId={evidenceId} alt={draft.description} onRemoved={() => undefined} />)}
      <RelatedIssues draft={saved ?? draft} />
      <RoutingBlock routing={draft.routing_preview} />
    </div>
  )
}

function PhotoSection({ draftId, evidenceIds, description, onChanged }: { draftId: string; evidenceIds: string[]; description: string; onChanged: () => void }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [file, setFile] = useState<File | null>(null)
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const input = useRef<HTMLInputElement>(null)
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")
  useEffect(() => {
    let active = true
    loadPendingEvidence().then((pending) => { if (active && pending) setFile((value) => value ?? pending) }).catch(() => undefined)
    return () => { active = false }
  }, [draftId])
  async function upload() {
    if (!file) return
    const limits = capabilities.data?.evidence
    if (limits && file.size > limits.max_bytes) { setError(t("fileTooLarge")); return }
    if (limits && file.type && !limits.media_types.includes(file.type)) { setError(t("wrongType")); return }
    if (!consent) { setError(t("c_photoConsentNeeded")); return }
    const body = new FormData()
    body.set("draft_id", draftId)
    body.set("consent", "true")
    body.set("file", file)
    setBusy(true)
    setError("")
    try {
      await api("/api/v1/evidence", { method: "POST", body })
      await clearPendingEvidence().catch(() => undefined)
      setFile(null)
      onChanged()
    } catch (caught) {
      setError(failure(caught, t("uploadFailed"), t))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="grid gap-3">
      <div>
        <span className="type-label">{t("c_addPhoto")}</span>
        <p className="text-sm text-muted">{t("c_photoHelps")}</p>
      </div>
      {evidenceIds.length > 0 ? (
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {evidenceIds.map((evidenceId) => <Thumbnail key={evidenceId} evidenceId={evidenceId} alt={description} onRemoved={onChanged} />)}
        </ul>
      ) : null}
      <button type="button" onClick={() => input.current?.click()} className="flex min-h-24 flex-col items-center justify-center gap-1.5 rounded-civic-lg border-2 border-dashed border-interactive-border bg-elevated px-4 py-4 text-center font-semibold text-ink hover:border-ember">
        <Camera className="size-7 text-ember" aria-hidden="true" />
        {file ? file.name : t("c_addPhoto")}
      </button>
      <input ref={input} className="sr-only" type="file" aria-label={t("uploadImage")} accept={imageAccept} capture="environment" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      {file ? (
        <div className="grid gap-3 rounded-civic-lg bg-secondary p-3">
          <label className="flex items-start gap-3">
            <input type="checkbox" className="mt-1 size-5 shrink-0 accent-[var(--color-ember)]" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
            <span className="text-sm leading-snug">{t("c_photoConsent")}</span>
          </label>
          <button type="button" onClick={() => void upload()} disabled={busy} className="inline-flex min-h-11 w-fit items-center gap-2 rounded-full bg-plum px-5 font-semibold text-white">
            {busy ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <Camera className="size-5" aria-hidden="true" />}{t("c_uploadPhoto")}
          </button>
        </div>
      ) : null}
      <Notice>{error}</Notice>
    </div>
  )
}

function Thumbnail({ evidenceId, alt, onRemoved }: { evidenceId: string; alt: string; onRemoved: () => void }) {
  const { t } = useTranslation()
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let objectUrl = ""
    let active = true
    apiBlob(`/api/v1/evidence/${evidenceId}/content`).then((blob) => { objectUrl = URL.createObjectURL(blob); if (active) setUrl(objectUrl) }).catch(() => undefined)
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [evidenceId])
  async function remove() {
    await api(`/api/v1/evidence/${evidenceId}`, { method: "DELETE" }).catch(() => undefined)
    onRemoved()
  }
  return (
    <li className="relative overflow-hidden rounded-2xl border border-line bg-elevated">
      {url ? <img src={url} alt={alt || t("citizenPhotograph")} className="aspect-square w-full object-cover" /> : <div className="grid aspect-square place-items-center"><LoaderCircle className="size-5 animate-spin text-muted" aria-hidden="true" /></div>}
      <button type="button" onClick={() => void remove()} className="absolute right-2 top-2 inline-flex min-h-9 items-center gap-1 rounded-full bg-plum/85 px-2.5 text-xs font-semibold text-white" aria-label={t("c_removePhoto")}>
        <Trash2 className="size-3.5" aria-hidden="true" />
      </button>
    </li>
  )
}

function RoutingBlock({ routing }: { routing: RoutingPreview | null }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  if (!routing) return null
  return (
    <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold text-navy">{t("routingTitle")}</summary>
      {open ? <section className="mt-3 grid gap-2">
        {routing.review_required ? <p>{t("reviewRequired")}</p> : null}
        {routing.jurisdiction_verified === false ? <p>{t("jurisdictionUnverified")}</p> : null}
        <p className="text-muted">{routing.source}</p>
        <RuleTrace routing={routing} />
        <ul>{(routing.candidates ?? []).map((candidate) => <li key={candidate.rule_id}><strong>{candidate.agency}</strong> — {candidate.reason}</li>)}</ul>
        <ul>{(routing.limitations ?? []).map((item) => <li key={item}>{item}</li>)}</ul>
        {routing.tasks ? <DependencyView tasks={routing.tasks} reasons={routing.dependencies} /> : null}
      </section> : null}
    </details>
  )
}

function RelatedIssues({ draft }: { draft: Draft }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const userId = useAuth((state) => state.principal?.id)
  const [open, setOpen] = useState(false)
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy"), enabled: open })
  const consents = useQuery({ queryKey: ["consents", userId], queryFn: () => api<Consent[]>("/api/v1/users/me/consents"), enabled: open })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities"), enabled: open })
  const related = useQuery({
    queryKey: ["related", draft.id, draft.latitude, draft.longitude, draft.evidence_ids.join(",")],
    enabled: open && draft.latitude != null && draft.longitude != null,
    queryFn: () => api<Related>(`/api/v1/complaint-drafts/${draft.id}/related-issues`),
  })
  const semantic = capabilities.data?.semantic_matching
  const textCanBeEnabled = semantic?.text.available && !latestGranted(consents.data ?? [], "EXTERNAL_LANGUAGE_MODEL_PROCESSING")
  const imageCanBeEnabled = semantic?.image.available && !latestGranted(consents.data ?? [], "EXTERNAL_IMAGE_PROCESSING")
  async function enableSemantic() {
    if (!policy.data) return
    if (textCanBeEnabled) await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "EXTERNAL_LANGUAGE_MODEL_PROCESSING", granted: true, policy_version: policy.data.version }) })
    if (imageCanBeEnabled) await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "EXTERNAL_IMAGE_PROCESSING", granted: true, policy_version: policy.data.version }) })
    await queryClient.invalidateQueries({ queryKey: ["consents", userId] })
    await queryClient.invalidateQueries({ queryKey: ["related", draft.id] })
  }
  return (
    <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold text-navy">{t("relatedTitle")}</summary>
      {open ? <section className="mt-3 grid gap-2">
        <p>{t("relatedNote")}</p>
        {textCanBeEnabled || imageCanBeEnabled ? <Button type="button" tone="quiet" disabled={!policy.data} onClick={() => void enableSemantic()}>{t("enableSemanticMatching")}</Button> : null}
        {semantic && !semantic.text.available && !semantic.image.available ? <p className="text-muted">{[semantic.text.reason, semantic.image.reason].filter(Boolean).join(" ")}</p> : null}
        {draft.latitude == null || draft.longitude == null ? <p className="text-muted">{t("draftNoPoint")}</p> : null}
        {related.data?.truncated ? <p>{t("truncatedList")}</p> : null}
        <ul className="mt-2 grid gap-2">{(related.data?.candidates ?? []).map((item) => {
          const distance = item.distance_band_m == null ? "" : `${t("distanceBand")} ${item.distance_band_m} m`
          const score = item.semantic_score == null ? "" : `${t("semanticScore")} ${item.semantic_score.toFixed(3)}`
          return <li key={item.issue_id} className="border border-line px-3 py-2">{[codeLabel(t, "category", item.category), codeLabel(t, "relationship", item.relationship), distance, score, codeLabel(t, "precision", item.location_precision), item.explanation].filter(Boolean).join(" · ")}</li>
        })}</ul>
        <ul>{(related.data?.limitations ?? []).map((item) => <li key={item} className="text-muted">{item}</li>)}</ul>
      </section> : null}
    </details>
  )
}

function EvidenceCard({ evidenceId, alt, onRemoved }: { evidenceId: string; alt: string; onRemoved: () => void }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const meta = useQuery({ queryKey: ["evidence", evidenceId], queryFn: () => api<EvidenceMeta>(`/api/v1/evidence/${evidenceId}`) })
  const [jobId, setJobId] = useState<string | null>(null)
  const [assessment, setAssessment] = useState<Assessment | null>(null)
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState("")
  const job = useQuery({
    queryKey: ["job", jobId],
    enabled: Boolean(jobId),
    queryFn: () => api<Job>(`/api/v1/jobs/${jobId}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (!status) return 2000
      return capabilities.data?.jobs.active.includes(status) ? 2000 : false
    },
  })
  useEffect(() => {
    let objectUrl = ""
    let active = true
    apiBlob(`/api/v1/evidence/${evidenceId}/content`).then((blob) => {
      objectUrl = URL.createObjectURL(blob)
      if (active) setUrl(objectUrl)
    }).catch(() => undefined)
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [evidenceId])
  useEffect(() => {
    const reference = job.data?.result_reference
    if (job.data?.status !== "SUCCEEDED" || !reference) return
    void api<Assessment>(`/api/v1/evidence/${evidenceId}/assessments/${reference}`).then(setAssessment)
  }, [evidenceId, job.data?.result_reference, job.data?.status])
  async function analyze() {
    setError("")
    try {
      const key = rememberKey(sessionStorage, `analysis:${evidenceId}:keyless`)
      const created = await api<Job>(`/api/v1/evidence/${evidenceId}/analysis-jobs`, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ provider: "keyless", share_with_google: false }) })
      setJobId(created.id)
    } catch (caught) {
      setError(failure(caught, t("unavailable"), t))
    }
  }
  async function cancel() {
    if (!job.data) return
    setError("")
    try {
      await api(`/api/v1/jobs/${job.data.id}/cancel`, { method: "POST" })
    } catch (caught) {
      setError(failure(caught, t("unavailable"), t))
    }
  }
  async function remove() {
    setError("")
    try {
      await api(`/api/v1/evidence/${evidenceId}`, { method: "DELETE" })
      onRemoved()
    } catch (caught) {
      setError(failure(caught, t("unavailable"), t))
    }
  }
  const mediaType = meta.data?.media_type ?? ""
  const isImage = mediaType.startsWith("image/")
  const isVideo = mediaType.startsWith("video/")
  return (
    <article className="grid gap-2 border border-line p-3">
      {url && isImage ? <img src={url} alt={alt || t("citizenPhotograph")} className="max-h-64 object-contain" /> : null}
      {url && isVideo ? <video src={url} controls className="max-h-64 w-full" /> : null}
      {url && !isImage && !isVideo ? <a className="underline" href={url} target="_blank" rel="noreferrer">{t("openEvidence")}</a> : null}
      <p>{meta.data ? [mediaType, meta.data.width > 0 && meta.data.height > 0 ? `${t("width")} ${meta.data.width} · ${t("height")} ${meta.data.height}` : ""].filter(Boolean).join(" · ") : t("loading")}</p>
      <CaptureList capture={meta.data?.capture} />
      {isImage ? <Button type="button" tone="quiet" onClick={() => void analyze()}>{t("checkImage")}</Button> : null}
      {job.data ? <p>{t("jobStatus")}: {codeLabel(t, "status", job.data.status)}{job.data.error_code ? ` · ${codeLabel(t, "status", job.data.error_code)}` : ""}</p> : null}
      {job.data && capabilities.data?.jobs.active.includes(job.data.status) ? <Button type="button" tone="quiet" onClick={() => void cancel()}>{t("cancelJob")}</Button> : null}
      {assessment ? <AssessmentView assessment={assessment} /> : null}
      <Button type="button" tone="critical" onClick={() => void remove()}>{t("removeEvidence")}</Button>
      <Notice>{error}</Notice>
    </article>
  )
}

export function AssessmentView({ assessment }: { assessment: Assessment }) {
  const { t } = useTranslation()
  const limitations = strings(assessment.limitations)
  const observations = strings(assessment.observations)
  const questions = strings(assessment.clarification_questions)
  return (
    <div>
      <h4 className="serif text-xl">{t("assessmentTitle")}</h4>
      {assessment.classification_available === false ? <p>{t("classificationUnavailable")}</p> : null}
      <p>{[codeLabel(t, "provider", typeof assessment.provider === "string" ? assessment.provider : ""), codeLabel(t, "mode", typeof assessment.mode === "string" ? assessment.mode : ""), codeLabel(t, "quality", typeof assessment.image_quality === "string" ? assessment.image_quality : "")].filter(Boolean).join(" · ")}</p>
      <ul>{observations.map((item) => <li key={item}>{item}</li>)}</ul>
      <ul>{questions.map((item) => <li key={item}>{item}</li>)}</ul>
      <ul>{limitations.map((item) => <li key={item}>{item}</li>)}</ul>
    </div>
  )
}


/** One cache entry per pin and photo set, shared by the review card and "Nearby reports". */
function relatedKey(draftId: string, draft: Pick<Draft, "latitude" | "longitude" | "evidence_ids"> | null | undefined) {
  return ["related", draftId, draft?.latitude, draft?.longitude, (draft?.evidence_ids ?? []).join(",")]
}
