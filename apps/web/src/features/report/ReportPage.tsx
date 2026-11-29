import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { useAuth } from "../../auth"
import { codeLabel, control } from "../../components/form"
import { Button, CaptureList, Field, Notice, RuleTrace, Surface, VoiceActionIcon } from "../../components/ui"
import { DependencyView } from "../graph/DependencyView"
import { PointPicker } from "../map/MapPage"
import type { Assessment, Capabilities, Consent, Conversation, Draft, EvidenceMeta, Job, Policy, Related, RoutingPreview, VoiceProvider, VoiceSession } from "../../domain"
import { latestGranted, strings } from "../../domain"
import { currentInterfaceLanguage } from "../../i18n"
import { ApiError, api, apiBlob } from "../../services/api"
import { rememberKey } from "../../services/keys"
import { clearPendingEvidence, loadPendingEvidence, savePendingEvidence } from "../../services/pendingEvidence"

function failure(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message || fallback : fallback
}

const APPROVAL_STORAGE = "nagarsuno.approval"
const VOICE_STORAGE = "nagarsuno.voice"

type ApprovalRecord = {
  workflow_id: string
  status: string
  draft_version?: number
  current_draft_version?: number
  stale?: boolean
  allowed_actions?: string[]
  interruption?: { type?: string; draft_version?: number; allowed_actions?: string[] }
}

function storedWorkflow(draftId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(APPROVAL_STORAGE) ?? "{}")
    if (!parsed || typeof parsed !== "object") return null
    const value = (parsed as Record<string, unknown>)[draftId]
    return typeof value === "string" ? value : null
  } catch { return null }
}

function storeWorkflow(draftId: string, workflowId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(APPROVAL_STORAGE) ?? "{}")
    const map = parsed && typeof parsed === "object" ? { ...(parsed as Record<string, string>) } : {}
    map[draftId] = workflowId
    sessionStorage.setItem(APPROVAL_STORAGE, JSON.stringify(map))
  } catch { /* a later reload can start the approval again */ }
}

function storedVoice(conversationId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(VOICE_STORAGE) ?? "{}")
    if (!parsed || typeof parsed !== "object") return null
    const value = (parsed as Record<string, unknown>)[conversationId]
    return typeof value === "string" ? value : null
  } catch { return null }
}

function storeVoice(conversationId: string, sessionId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(VOICE_STORAGE) ?? "{}")
    const map = parsed && typeof parsed === "object" ? { ...(parsed as Record<string, string>) } : {}
    map[conversationId] = sessionId
    sessionStorage.setItem(VOICE_STORAGE, JSON.stringify(map))
  } catch { /* the next visit can start a new simulation */ }
}

function clearVoice(conversationId: string) {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(VOICE_STORAGE) ?? "{}")
    if (!parsed || typeof parsed !== "object") return
    const map = { ...(parsed as Record<string, string>) }
    delete map[conversationId]
    sessionStorage.setItem(VOICE_STORAGE, JSON.stringify(map))
  } catch { /* the missing session is already unusable */ }
}

function liveVoiceMode(provider: VoiceProvider | null | undefined) {
  return provider === "deepgram" || provider === "wispr_flow" ? provider : null
}

function audioSessionMode(mode: string | null | undefined) {
  return mode === "deepgram" || mode === "wispr_flow"
}

function writeAscii(view: DataView, offset: number, value: string) {
  for (let index = 0; index < value.length; index += 1) view.setUint8(offset + index, value.charCodeAt(index))
}

function encodePcm16Wav(samples: Float32Array, sampleRate: number) {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  writeAscii(view, 0, "RIFF")
  view.setUint32(4, 36 + samples.length * 2, true)
  writeAscii(view, 8, "WAVE")
  writeAscii(view, 12, "fmt ")
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeAscii(view, 36, "data")
  view.setUint32(40, samples.length * 2, true)
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]))
    view.setInt16(44 + index * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
  }
  return new Blob([view], { type: "audio/wav" })
}

async function wisprReadyWav(blob: Blob) {
  const audioContext = new AudioContext()
  try {
    const decoded = await audioContext.decodeAudioData(await blob.arrayBuffer())
    const sampleRate = 16000
    const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * sampleRate), sampleRate)
    const source = offline.createBufferSource()
    source.buffer = decoded
    source.connect(offline.destination)
    source.start(0)
    const rendered = await offline.startRendering()
    return encodePcm16Wav(rendered.getChannelData(0), sampleRate)
  } finally {
    void audioContext.close()
  }
}

function approvalView(record: ApprovalRecord) {
  return {
    status: record.status,
    stale: record.stale === true,
    draftVersion: record.interruption?.draft_version ?? record.draft_version,
    actions: record.interruption?.allowed_actions ?? record.allowed_actions ?? [],
    type: record.interruption?.type,
  }
}

export function ReportStart() {
  const { t, i18n } = useTranslation()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const id = useAuth((state) => state.principal?.id)
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const consents = useQuery({ queryKey: ["consents", id], queryFn: () => api<Consent[]>("/api/v1/users/me/consents") })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const granted = latestGranted(consents.data ?? [], "CONVERSATION_STORAGE")
  async function begin(mode: string) {
    setBusy(true)
    setError("")
    try {
      if (!granted && policy.data) {
        await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "CONVERSATION_STORAGE", granted: true, policy_version: policy.data.version }) })
      }
      const created = await api<Conversation>("/api/v1/conversations", { method: "POST", body: JSON.stringify({ language: currentInterfaceLanguage(i18n.resolvedLanguage ?? i18n.language) }) })
      navigate(`/app/report/${created.id}?mode=${mode}`)
    } catch (caught) {
      setError(failure(caught, t("unavailable")))
    } finally {
      setBusy(false)
    }
  }
  const mode = params.get("mode") === "simulation" ? "simulation" : "text"
  const liveVoiceAvailable = Boolean(capabilities.data?.voice.live_voice.available)
  return (
    <div className="mx-auto grid w-full max-w-3xl gap-6 pt-4 sm:pt-8">
      <div className="text-center">
        <h1 className="text-4xl text-navy sm:text-5xl">{t("whatNeedsFixing")}</h1>
        <p className="mx-auto mt-3 max-w-md text-lg text-muted">{t("intakeEnglish")}</p>
      </div>
      <Surface className="p-5">
        <h2 className="text-lg">{t("consentTitle")}</h2>
        <p className="mt-2">{policy.data?.conversation_storage}</p>
        <p className="mt-2 text-muted">{t("consentLead")}</p>
      </Surface>
      <div className="rounded-civic-xl bg-white p-3 shadow-civic-md">
        <p className="px-3 py-3 text-muted">{mode === "simulation" ? liveVoiceAvailable ? t("liveVoiceReady") : t("simulationNotice") : t("textAvailable")}</p>
        <div className="flex flex-wrap items-center justify-end gap-2 px-1">
          <Button type="button" tone="quiet" disabled={busy || !policy.data} onClick={() => void begin("text")}>{t("typeInstead")}</Button>
          <button type="button" className="grid h-11 w-11 place-items-center rounded-full bg-teal text-white disabled:opacity-50" disabled={busy || !policy.data} aria-label={t("guidedReport")} onClick={() => void begin("simulation")}>
            <VoiceActionIcon />
          </button>
        </div>
      </div>
      <Notice>{error}</Notice>
    </div>
  )
}

export function ReportPage() {
  const { conversationId = "" } = useParams()
  const [params] = useSearchParams()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const userId = useAuth((state) => state.principal?.id)
  const conversation = useQuery({ queryKey: ["conversation", conversationId], queryFn: () => api<Conversation>(`/api/v1/conversations/${conversationId}`) })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const [answer, setAnswer] = useState("")
  const [error, setError] = useState("")
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const autoVoiceStartedRef = useRef(false)
  const [recording, setRecording] = useState(false)
  const [attachmentsOpen, setAttachmentsOpen] = useState(false)
  const simulation = params.get("mode") === "simulation"
  const [voiceId, setVoiceId] = useState<string | null>(null)
  const activeVoiceId = voiceId ?? (simulation ? storedVoice(conversationId) : null)
  const voiceQuery = useQuery({
    queryKey: ["voice", activeVoiceId],
    enabled: simulation && Boolean(activeVoiceId),
    queryFn: () => api<VoiceSession>(`/api/v1/voice/sessions/${activeVoiceId}`),
  })
  const voice = voiceQuery.data ?? null
  const voiceLive = voice?.status === "CONNECTED"
  const configuredLiveMode = liveVoiceMode(capabilities.data?.voice.live_voice.provider)
  const liveVoiceAvailable = Boolean(configuredLiveMode && capabilities.data?.voice.live_voice.available)
  const mediaTypes = capabilities.data?.evidence.media_types ?? []
  const imageAccept = mediaTypes.filter((type) => type.startsWith("image/")).join(",")
  const documentAccept = mediaTypes.filter((type) => type === "application/pdf").join(",")
  const videoAccept = mediaTypes.filter((type) => type.startsWith("video/")).join(",")
  useEffect(() => {
    if (voiceQuery.error instanceof ApiError && voiceQuery.error.status === 404) {
      clearVoice(conversationId)
      setVoiceId(null)
    }
  }, [voiceQuery.error, conversationId])
  const data = conversation.data
  const pending = data?.clarification?.field || data?.state.pending
  const question = data?.clarification?.question || data?.state.question || ""
  useEffect(() => {
    if (!data || answer || pending === "category") return
    const key = `nagarsuno.quickText:${data.id}`
    const stored = sessionStorage.getItem(key)
    if (!stored) return
    setAnswer(stored)
    sessionStorage.removeItem(key)
  }, [answer, data, pending])
  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] })
  }
  async function send(content: string) {
    if (!data) return
    setError("")
    const key = rememberKey(sessionStorage, `message:${data.id}:${data.revision}:${content}`)
    try {
      if (voiceLive && voice?.mode === "simulation" && simulation) {
        const turnId = rememberKey(sessionStorage, `turn:${voice.id}:${data.revision}:${content}`)
        await api(`/api/v1/voice/sessions/${voice.id}/turns`, { method: "POST", body: JSON.stringify({ turn_id: turnId, transcript: content, is_final: true, expected_revision: data.revision }) })
      } else {
        await api(`/api/v1/conversations/${data.id}/messages`, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ content, expected_revision: data.revision }) })
      }
      setAnswer("")
      await refresh()
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) await refresh()
      setError(failure(caught, t("conflict")))
    }
  }
  async function startVoice() {
    if (!data) return
    setError("")
    try {
      const mode = configuredLiveMode ?? "simulation"
      if (audioSessionMode(mode)) {
        const policyVersion = policy.data?.version
        if (!policyVersion) throw new Error(t("unavailable"))
        await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "MICROPHONE_PROCESSING", granted: true, policy_version: policyVersion }) })
        await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "EXTERNAL_SPEECH_PROCESSING", granted: true, policy_version: policyVersion }) })
      }
      const created = await api<VoiceSession>("/api/v1/voice/sessions", { method: "POST", body: JSON.stringify({ conversation_id: data.id, mode }) })
      storeVoice(data.id, created.id)
      queryClient.setQueryData(["voice", created.id], created)
      setVoiceId(created.id)
      return created
    } catch (caught) {
      setError(failure(caught, t("liveVoiceUnavailable")))
    }
  }
  async function endVoice() {
    if (!voice) return
    if (recording) recorderRef.current?.stop()
    await api(`/api/v1/voice/sessions/${voice.id}`, { method: "DELETE" })
    queryClient.setQueryData(["voice", voice.id], { ...voice, status: "CLOSED" })
  }
  async function transcribeAudio(blob: Blob, session: VoiceSession | null = voice) {
    if (!session || !data) return
    const upload = session.mode === "wispr_flow" ? await wisprReadyWav(blob) : blob
    const body = new FormData()
    body.set("audio", upload, `turn.${upload.type.includes("webm") ? "webm" : "wav"}`)
    const result = await api<{ transcript: string }>(`/api/v1/voice/sessions/${session.id}/transcriptions`, { method: "POST", body })
    setAnswer((current) => [current.trim(), result.transcript.trim()].filter(Boolean).join(" "))
  }
  async function startRecording(session: VoiceSession | null = voice) {
    if (!session || session.status !== "CONNECTED" || !audioSessionMode(session.mode)) return
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError(t("microphoneUnavailable"))
      return
    }
    setError("")
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    chunksRef.current = []
    const recorder = new MediaRecorder(stream)
    recorderRef.current = recorder
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop())
      const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" })
      setRecording(false)
      if (blob.size > 0) void transcribeAudio(blob, session).catch((caught) => setError(failure(caught, t("liveVoiceUnavailable"))))
    }
    setRecording(true)
    recorder.start()
  }
  function stopRecording() {
    recorderRef.current?.stop()
  }
  function composerVoiceLabel() {
    if (recording) return t("stopAndTranscribe")
    if (voiceLive && audioSessionMode(voice?.mode)) return t("recordAnswer")
    return liveVoiceAvailable ? t("startLiveVoice") : t("guidedReport")
  }
  async function useComposerVoice() {
    if (!simulation) {
      navigate(`/app/report/${conversationId}?mode=simulation`)
      return
    }
    if (recording) {
      stopRecording()
    } else if (voiceLive && audioSessionMode(voice?.mode)) {
      await startRecording()
    } else if (!voiceLive) {
      const created = await startVoice()
      if (audioSessionMode(created?.mode)) await startRecording(created)
    }
  }
  async function attachPending(file: File | null) {
    if (!file) return
    try {
      await savePendingEvidence(file)
      setAttachmentsOpen(false)
      setError(t("pendingEvidenceSaved"))
    } catch (caught) {
      setError(failure(caught, t("unavailable")))
    }
  }
  useEffect(() => {
    if (params.get("start") !== "voice" || !simulation || autoVoiceStartedRef.current || !data || !capabilities.data || !policy.data) return
    autoVoiceStartedRef.current = true
    void useComposerVoice()
  }, [capabilities.data, data, params, policy.data, simulation])
  if (!data) return <p>{conversation.isError ? t("unavailable") : t("loading")}</p>
  return (
    <div className="grid gap-8 lg:grid-cols-[1.1fr_0.9fr]">
      <section className="grid gap-4">
        <h1 className="serif text-4xl text-navy">{t("pendingQuestion")}</h1>
        {params.get("mode") === "simulation" ? <p className="border-l-4 border-amber-ink bg-white px-3 py-2">{liveVoiceAvailable ? t("liveVoiceReady") : t("simulationNotice")}</p> : null}
        {!liveVoiceAvailable ? <p className="text-muted">{t("liveVoiceUnavailable")} {capabilities.data?.voice.live_voice.reason}</p> : <p className="text-muted">{t("liveVoiceReady")}</p>}
        <Surface>
          <ol aria-live="polite">
            {(data.messages ?? []).map((message, index) => (
              <li key={`${message.role}-${index}`} className="border-b border-line px-4 py-4 last:border-b-0 sm:px-5">
                <div className="flex min-w-0 gap-3">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-elevated text-sm font-semibold" aria-hidden="true">{message.role === "assistant" ? "N" : "Y"}</span>
                  <p className={message.role === "assistant" ? "min-w-0 flex-1 font-semibold" : "min-w-0 flex-1 rounded-2xl bg-elevated px-3 py-2"}>{message.content}</p>
                </div>
              </li>
            ))}
          </ol>
        </Surface>
        {data.draft_id ? <p>{data.case_id ? <>{t("complaintLocked")} <Link to={`/app/complaints/${data.case_id}`}>{t("openCase")}</Link></> : t("draftNotSubmitted")}</p> : (
          <form className="rounded-civic-xl bg-composer p-3 text-white shadow-civic-lg" onSubmit={(event) => { event.preventDefault(); if (answer.trim()) void send(answer) }}>
            <p className="px-3 py-2 text-lg font-semibold">{question}</p>
            {data.clarification && data.clarification.type !== "CLARIFICATION_REQUIRED" ? <p className="px-3 text-white/70">{t("unknownInterruption")}</p> : null}
            {pending === "category" ? (
              <fieldset className="grid gap-2 px-1 pb-2 sm:px-3">
                <legend className="mb-1 px-2 text-sm text-white/65">{t("category")}</legend>
                {(capabilities.data?.intake.categories ?? []).map((category) => (
                  <label key={category} className={`flex min-h-11 items-center gap-3 rounded-2xl px-3 text-white/90 transition ${answer === category ? "bg-white text-composer-action-ink" : "bg-composer-control hover:bg-white/10"}`}>
                    <input className="accent-teal" type="radio" name="category" value={category} checked={answer === category} onChange={() => setAnswer(category)} />
                    {codeLabel(t, "category", category)}
                  </label>
                ))}
              </fieldset>
            ) : (
              <label className="grid gap-2 px-1 pb-2 sm:px-3">
                <span className="px-2 text-sm text-white/65">{t("yourAnswer")}</span>
                <textarea className="min-h-28 w-full resize-y rounded-civic-lg border-0 bg-composer-control px-4 py-3 text-white outline-none placeholder:text-white/35" value={answer} onChange={(event) => setAnswer(event.target.value)} />
              </label>
            )}
            {recording ? (
              <div className="mx-1 mb-2 flex min-h-11 items-center gap-3 rounded-full bg-composer-control px-4 text-white ring-1 ring-white/10" role="status" aria-label={t("listening")}>
                <span className="grid h-7 w-7 place-items-center rounded-full border border-white/20" aria-hidden="true">×</span>
                <span className="flex min-w-0 flex-1 items-center gap-1" aria-hidden="true">
                  {Array.from({ length: 32 }).map((_, index) => <span key={index} className="h-1 w-1 rounded-full bg-white/70 odd:h-2 even:opacity-60" />)}
                </span>
                <span className="h-3.5 w-3.5 rounded-sm bg-white" aria-hidden="true" />
              </div>
            ) : null}
            <div className="flex flex-wrap items-center justify-end gap-2 px-1">
              <button type="button" className="grid h-11 w-11 place-items-center rounded-full bg-composer-control text-white hover:bg-white/10" aria-label={t("addEvidence")} onClick={() => setAttachmentsOpen((open) => !open)}>
                <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
              </button>
              {answer.trim() ? (
                <button type="submit" className="grid h-11 w-11 place-items-center rounded-full bg-white text-composer-action-ink disabled:opacity-50" aria-label={t("sendAnswer")}>
                  <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 18V6M7 11l5-5 5 5" fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
                </button>
              ) : (
                <button type="button" className="grid h-11 w-11 place-items-center rounded-full bg-white text-composer-action-ink disabled:opacity-50" aria-label={composerVoiceLabel()} onClick={() => void useComposerVoice()}>
                  <VoiceActionIcon recording={recording} live={liveVoiceAvailable} />
                </button>
              )}
            </div>
            {attachmentsOpen ? (
              <div className="mt-3 flex flex-wrap gap-2 rounded-civic-lg bg-composer-panel p-3 text-sm text-white">
                <label className="cursor-pointer rounded-full bg-white/10 px-4 py-2">{t("attachPhoto")}<input className="sr-only" type="file" accept={imageAccept} onChange={(event) => void attachPending(event.target.files?.[0] ?? null)} /></label>
                <label className="cursor-pointer rounded-full bg-white/10 px-4 py-2">{t("takePicture")}<input className="sr-only" type="file" accept={imageAccept} capture="environment" onChange={(event) => void attachPending(event.target.files?.[0] ?? null)} /></label>
                <label className="cursor-pointer rounded-full bg-white/10 px-4 py-2">{t("attachDocument")}<input className="sr-only" type="file" accept={documentAccept} onChange={(event) => void attachPending(event.target.files?.[0] ?? null)} /></label>
                <label className="cursor-pointer rounded-full bg-white/10 px-4 py-2">{t("attachVideo")}<input className="sr-only" type="file" accept={videoAccept} onChange={(event) => void attachPending(event.target.files?.[0] ?? null)} /></label>
              </div>
            ) : null}
          </form>
        )}
        {simulation && !data.draft_id ? (
          <div className="flex flex-wrap items-center gap-3">
            {voiceLive ? <Button type="button" tone="quiet" onClick={() => void endVoice()}>{audioSessionMode(voice.mode) ? t("endLiveVoice") : t("endVoice")}</Button> : null}
            {voice ? <p>{t("voiceStatus")}: {codeLabel(t, "status", voice.status)}. {t("audioFlag")}: {voice.audio_processed ? t("yes") : t("no")}. {t("voiceKeepsDraft")}</p> : null}
          </div>
        ) : null}
        <Notice>{error}</Notice>
        <button type="button" className="min-h-11 text-left underline" onClick={() => void refresh()}>{t("refreshConversation")}</button>
      </section>
      {data.draft_id ? <DraftPanel draftId={data.draft_id} userId={userId} onSubmitted={(caseId) => navigate(`/app/complaints/${caseId}`)} /> : null}
    </div>
  )
}

function DraftPanel({ draftId, userId, onSubmitted }: { draftId: string; userId?: string; onSubmitted: (caseId: string) => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const draft = useQuery({ queryKey: ["draft", draftId], queryFn: () => api<Draft>(`/api/v1/complaint-drafts/${draftId}`) })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [form, setForm] = useState<Draft | null>(null)
  const [typedCoordinates, setTypedCoordinates] = useState<{ latitude?: string; longitude?: string; uncertainty?: string }>({})
  const [error, setError] = useState("")
  const [workflowId, setWorkflowId] = useState<string | null>(() => storedWorkflow(draftId))
  const approval = useQuery({
    queryKey: ["approval", workflowId],
    enabled: Boolean(workflowId),
    queryFn: () => api<ApprovalRecord>(`/api/v1/approval-workflows/${workflowId}`),
  })
  const view = approval.data ? approvalView(approval.data) : null
  useEffect(() => {
    if (approval.error instanceof ApiError && approval.error.status === 404) setWorkflowId(null)
  }, [approval.error])
  useEffect(() => {
    if (draft.data && form?.version !== draft.data.version) {
      setForm(draft.data)
      setTypedCoordinates({})
    }
  }, [draft.data, form?.version])
  const current = form ?? draft.data
  const saved = draft.data
  const unsaved = Boolean(saved && form && (form.category !== saved.category || form.description !== saved.description || form.location !== saved.location || form.latitude !== saved.latitude || form.longitude !== saved.longitude || form.location_source !== saved.location_source || form.location_uncertainty_m !== saved.location_uncertainty_m || form.public_issue !== saved.public_issue))
  if (!current) return <p>{t("loading")}</p>
  function update(patch: Partial<Draft>) {
    setForm({ ...current!, ...patch })
  }
  function showCoordinate(typed: string | undefined, value: number | null) {
    return typed !== undefined ? typed : value == null ? "" : String(value)
  }
  function unfinishedNumber(text: string) {
    return text.trim() !== "" && !Number.isFinite(Number(text))
  }
  const latitudeText = showCoordinate(typedCoordinates.latitude, current.latitude)
  const longitudeText = showCoordinate(typedCoordinates.longitude, current.longitude)
  const uncertaintyText = showCoordinate(typedCoordinates.uncertainty, current.location_uncertainty_m)
  const invalidCoordinate = unfinishedNumber(latitudeText) || unfinishedNumber(longitudeText) || unfinishedNumber(uncertaintyText)
  const missingMapPoint = current.latitude == null || current.longitude == null || !current.location_source
  const reviewBlocked = unsaved || invalidCoordinate || missingMapPoint
  const locationSources = capabilities.data?.intake.location_sources ?? []
  function manualLocationSource() {
    if (locationSources.includes("manual")) return "manual"
    if (locationSources.includes("user_selected")) return "user_selected"
    return current!.location_source
  }
  function changeCoordinate(field: "latitude" | "longitude" | "uncertainty", text: string) {
    setTypedCoordinates((typed) => ({ ...typed, [field]: text }))
    const numeric = field === "uncertainty" ? "location_uncertainty_m" : field
    if (field === "uncertainty") {
      if (text.trim() === "") update({ [numeric]: null })
      else {
        const value = Number(text)
        if (Number.isFinite(value)) update({ [numeric]: value })
      }
      return
    }
    const nextLatitude = field === "latitude" ? (text.trim() === "" ? null : Number(text)) : current!.latitude
    const nextLongitude = field === "longitude" ? (text.trim() === "" ? null : Number(text)) : current!.longitude
    if (text.trim() === "") {
      update({ [numeric]: null, ...(nextLatitude == null && nextLongitude == null ? { location_source: null, location_uncertainty_m: null } : {}) })
      return
    }
    const value = Number(text)
    if (Number.isFinite(value)) update({ [numeric]: value, location_source: manualLocationSource(), location_uncertainty_m: null })
  }
  async function save() {
    if (!form || !unsaved || invalidCoordinate) return
    setError("")
    if ((form.latitude == null) !== (form.longitude == null)) { setError(t("coordinatePair")); return }
    if (form.latitude != null && !form.location_source) { setError(t("sourceRequired")); return }
    try {
      await api(`/api/v1/complaint-drafts/${draftId}`, { method: "PATCH", body: JSON.stringify({ category: form.category, description: form.description, location: form.location, latitude: form.latitude, longitude: form.longitude, location_source: form.location_source, location_uncertainty_m: form.location_uncertainty_m, public_issue: form.public_issue }) })
      await queryClient.invalidateQueries({ queryKey: ["draft", draftId] })
      if (workflowId) await queryClient.invalidateQueries({ queryKey: ["approval", workflowId] })
    } catch (caught) {
      setError(failure(caught, t("conflict")))
    }
  }
  async function beginApproval() {
    if (!current) return
    setError("")
    try {
      const created = await api<ApprovalRecord>(`/api/v1/complaint-drafts/${draftId}/approval-workflows?version=${current.version}`, { method: "POST" })
      storeWorkflow(draftId, created.workflow_id)
      queryClient.setQueryData(["approval", created.workflow_id], created)
      setWorkflowId(created.workflow_id)
    } catch (caught) {
      setError(failure(caught, t("staleApproval")))
    }
  }
  async function approve(action: "approve" | "reject") {
    if (!workflowId || !view?.draftVersion) return
    setError("")
    try {
      const result = await api<ApprovalRecord>(`/api/v1/approval-workflows/${workflowId}/resume`, { method: "POST", body: JSON.stringify({ action, draft_version: view.draftVersion }) })
      queryClient.setQueryData(["approval", workflowId], result)
      await queryClient.invalidateQueries({ queryKey: ["draft", draftId] })
      await queryClient.invalidateQueries({ queryKey: ["approval", workflowId] })
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) setError(t("staleApproval"))
      else setError(failure(caught, t("conflict")))
    }
  }
  async function submit() {
    const record = draft.data
    if (!record || record.confirmed_version !== record.version) return
    const key = rememberKey(sessionStorage, `case:${record.id}:${record.version}`)
    try {
      const created = await api<{ id: string }>("/api/v1/cases", { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ draft_id: record.id }) })
      onSubmitted(created.id)
    } catch (caught) {
      setError(failure(caught, t("conflict")))
    }
  }
  return (
    <Surface className="grid gap-4 p-5 sm:p-6">
      <h2 className="serif text-3xl text-navy">{t("draftTitle")}</h2>
      <p>{t("fieldFromYou")} · {t("draftVersion")} {current.version} · {current.confirmed_version === current.version ? t("confirmed") : t("notConfirmed")}</p>
      <Field label={t("category")}>
        <select className={control} value={current.category} onChange={(event) => update({ category: event.target.value })}>
          {(capabilities.data?.intake.categories ?? [current.category]).map((category) => <option key={category} value={category}>{codeLabel(t, "category", category)}</option>)}
        </select>
      </Field>
      <Field label={t("description")}><textarea className={`${control} min-h-28 py-2`} value={current.description} onChange={(event) => update({ description: event.target.value })} /></Field>
      <Field label={t("location")}><input className={control} value={current.location} onChange={(event) => update({ location: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("latitude")}><input className={control} inputMode="decimal" value={latitudeText} onChange={(event) => changeCoordinate("latitude", event.target.value)} /></Field>
        <Field label={t("longitude")}><input className={control} inputMode="decimal" value={longitudeText} onChange={(event) => changeCoordinate("longitude", event.target.value)} /></Field>
      </div>
      {missingMapPoint ? <p>{current.latitude == null || current.longitude == null ? t("draftNoPoint") : t("sourceRequired")}</p> : null}
      {invalidCoordinate ? <p>{t("coordinateNumber")}</p> : null}
      <PointPicker latitude={current.latitude} longitude={current.longitude} onPick={(latitude, longitude) => { setTypedCoordinates((typed) => ({ ...typed, latitude: String(latitude), longitude: String(longitude), uncertainty: "" })); update({ latitude, longitude, location_source: (capabilities.data?.intake.location_sources ?? []).includes("user_selected") ? "user_selected" : current.location_source, location_uncertainty_m: null }) }} />
      <Field label={t("locationSource")}>
        <select className={control} value={current.location_source ?? ""} onChange={(event) => update({ location_source: event.target.value || null })}>
          <option value="" />
          {(capabilities.data?.intake.location_sources ?? []).map((source) => <option key={source} value={source}>{codeLabel(t, "location", source)}</option>)}
        </select>
      </Field>
      <Field label={t("uncertainty")}><input className={control} inputMode="decimal" value={uncertaintyText} onChange={(event) => changeCoordinate("uncertainty", event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={current.public_issue} onChange={(event) => update({ public_issue: event.target.checked })} />{t("publicIssue")}</label>
      {unsaved ? <p>{t("unsavedComplaint")}</p> : null}
      <Button type="button" onClick={() => void save()} disabled={!unsaved || invalidCoordinate}>{t("saveDraft")}</Button>
      {(capabilities.data?.intake.location_sources ?? []).includes("gps") ? <Button type="button" tone="quiet" onClick={() => {
        if (!navigator.geolocation) { setError(t("locationDenied")); return }
        navigator.geolocation.getCurrentPosition((position) => {
          setTypedCoordinates((typed) => ({ ...typed, latitude: String(position.coords.latitude), longitude: String(position.coords.longitude), uncertainty: String(position.coords.accuracy) }))
          update({ latitude: position.coords.latitude, longitude: position.coords.longitude, location_source: "gps", location_uncertainty_m: position.coords.accuracy })
        }, () => setError(t("locationDenied")))
      }}>{t("useMyLocation")}</Button> : null}
      <EvidenceList draftId={draftId} evidenceIds={current.evidence_ids} description={current.description} userId={userId} onChanged={() => { void queryClient.invalidateQueries({ queryKey: ["draft", draftId] }); if (workflowId) void queryClient.invalidateQueries({ queryKey: ["approval", workflowId] }) }} />
      <RelatedIssues draft={draft.data ?? current} />
      <RoutingBlock routing={current.routing_preview} />
      <div className="grid gap-2">
        <Button type="button" tone="quiet" disabled={reviewBlocked} onClick={() => void beginApproval()}>{t("interruption")}</Button>
        {view?.stale ? <p>{t("staleApproval")}</p> : null}
        {view && !view.stale && view.actions.length === 0 && view.status === "REJECT" ? <p>{t("approvalRejected")}</p> : null}
        {view?.type && view.type !== "COMPLAINT_APPROVAL" ? <p>{t("unknownInterruption")}</p> : null}
        {view && !view.stale && view.actions.length > 0 && (!view.type || view.type === "COMPLAINT_APPROVAL") ? (
          <div className="grid gap-2">
            <p>{t("workflowStatus")}: {codeLabel(t, "status", view.status)} · {t("version")} {view.draftVersion}</p>
            {view.actions.includes("approve") ? <Button type="button" disabled={reviewBlocked} onClick={() => void approve("approve")}>{t("approveComplaint")}</Button> : null}
            {view.actions.includes("reject") ? <Button type="button" tone="quiet" disabled={reviewBlocked} onClick={() => void approve("reject")}>{t("rejectComplaint")}</Button> : null}
          </div>
        ) : null}
        {draft.data?.confirmed_version === draft.data?.version ? <Button type="button" disabled={reviewBlocked} onClick={() => void submit()}>{t("submitComplaint")}</Button> : null}
        <p className="text-muted">{t("exactlyOne")} {t("notSent")}</p>
      </div>
      <Notice>{error}</Notice>
    </Surface>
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

function EvidenceList({ draftId, evidenceIds, description, onChanged }: { draftId: string; evidenceIds: string[]; description: string; userId?: string; onChanged: () => void }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const [file, setFile] = useState<File | null>(null)
  const [consent, setConsent] = useState(false)
  const [error, setError] = useState("")
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const mediaTypes = capabilities.data?.evidence.media_types ?? []
  const imageAccept = mediaTypes.filter((type) => type.startsWith("image/")).join(",")
  const documentAccept = mediaTypes.filter((type) => type === "application/pdf").join(",")
  const videoAccept = mediaTypes.filter((type) => type.startsWith("video/")).join(",")
  async function upload() {
    if (!file) return
    const limits = capabilities.data?.evidence
    if (limits && file.size > limits.max_bytes) { setError(t("fileTooLarge")); return }
    if (limits && file.type && !limits.media_types.includes(file.type)) { setError(t("wrongType")); return }
    if (!consent) { setError(t("storageConsentRequired")); return }
    const body = new FormData()
    body.set("draft_id", draftId)
    body.set("consent", "true")
    body.set("file", file)
    try {
      await api("/api/v1/evidence", { method: "POST", body })
      await clearPendingEvidence().catch(() => undefined)
      setFile(null)
      onChanged()
    } catch (caught) {
      setError(failure(caught, t("uploadFailed")))
    }
  }
  useEffect(() => {
    let active = true
    loadPendingEvidence().then((pending) => {
      if (active && pending) setFile((current) => current ?? pending)
    }).catch(() => undefined)
    return () => { active = false }
  }, [draftId])
  return (
    <section className="grid gap-3">
      <h3 className="serif text-2xl">{t("evidenceTitle")}</h3>
      <p>{policy.data?.evidence}</p>
      <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />{t("evidenceConsent")}</label>
      <div className="rounded-civic-xl bg-elevated p-3">
        <p className="px-3 pb-2 text-sm text-muted">{t("attachmentHint")} {(capabilities.data?.evidence.media_types ?? []).join(", ")}</p>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full bg-white px-4 shadow-civic-sm">
            <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><rect x="4" y="5" width="16" height="14" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="m7 16 3.5-4 2.5 3 2-2.5L18 16" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
            <span>{t("attachPhoto")}</span>
            <input className="sr-only" type="file" aria-label={t("uploadImage")} accept={imageAccept} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full bg-white px-4 shadow-civic-sm">
            <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M8 7h1.6l1-1.5h2.8l1 1.5H16a4 4 0 0 1 4 4v4a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4v-4a4 4 0 0 1 4-4Z" fill="none" stroke="currentColor" strokeWidth="1.6" /><circle cx="12" cy="13" r="3" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
            <span>{t("takePicture")}</span>
            <input className="sr-only" type="file" aria-label={t("takePicture")} accept={imageAccept} capture="environment" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full bg-white px-4 shadow-civic-sm">
            <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M7 3h7l4 4v14H7z" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M14 3v5h5M9 13h6M9 17h6" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
            <span>{t("attachDocument")}</span>
            <input className="sr-only" type="file" aria-label={t("attachDocument")} accept={documentAccept} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full bg-white px-4 shadow-civic-sm">
            <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><rect x="4" y="6" width="11" height="12" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="m15 10 5-3v10l-5-3" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
            <span>{t("attachVideo")}</span>
            <input className="sr-only" type="file" aria-label={t("attachVideo")} accept={videoAccept} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
        </div>
        {file ? <p className="px-3 pt-2 text-sm">{file.name}</p> : null}
      </div>
      <Button type="button" onClick={() => void upload()} disabled={!file}>{t("uploadEvidence")}</Button>
      {evidenceIds.map((evidenceId) => <EvidenceCard key={evidenceId} evidenceId={evidenceId} alt={description} onRemoved={onChanged} />)}
      {evidenceIds.length === 0 ? <p>{t("noEvidenceYet")}</p> : null}
      <Notice>{error}</Notice>
    </section>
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
      setError(failure(caught, t("unavailable")))
    }
  }
  async function cancel() {
    if (!job.data) return
    setError("")
    try {
      await api(`/api/v1/jobs/${job.data.id}/cancel`, { method: "POST" })
    } catch (caught) {
      setError(failure(caught, t("unavailable")))
    }
  }
  async function remove() {
    setError("")
    try {
      await api(`/api/v1/evidence/${evidenceId}`, { method: "DELETE" })
      onRemoved()
    } catch (caught) {
      setError(failure(caught, t("unavailable")))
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

export function ReportLink() {
  return <Link to="/app/report" />
}
