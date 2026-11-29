import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router-dom"
import { useAuth } from "../../auth"
import { Button, LanguageSelect, Notice, VoiceActionIcon } from "../../components/ui"
import type { Capabilities, Policy, Principal } from "../../domain"
import { ApiError, adoptSession, api, type SessionResponse } from "../../services/api"
import { savePendingEvidence } from "../../services/pendingEvidence"
import { useVoiceDictation } from "../report/dictation"

function useCapabilities() {
  return useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
}

export function Landing() {
  const { t } = useTranslation()
  const capabilities = useCapabilities()
  const principal = useAuth((state) => state.principal)
  const setPrincipal = useAuth((state) => state.setPrincipal)
  const navigate = useNavigate()
  const [error, setError] = useState("")
  const [landingText, setLandingText] = useState("")
  const [attachmentsOpen, setAttachmentsOpen] = useState(false)
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")
  const documentAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type === "application/pdf").join(",")
  const videoAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("video/")).join(",")
  const dictation = useVoiceDictation({
    policyVersion: policy.data?.version,
    unavailableMessage: t("microphoneUnavailable"),
    failedMessage: t("liveVoiceUnavailable"),
    onError: setError,
    onTranscript: (transcript) => setLandingText((current) => [current.trim(), transcript.trim()].filter(Boolean).join(" ")),
  })
  async function enter(persona: "citizen" | "officer", destination?: string) {
    setError("")
    try {
      adoptSession(await api<SessionResponse>("/api/v1/auth/demo", { method: "POST", body: JSON.stringify({ persona }) }))
      const me = await api<Principal>("/api/v1/users/me")
      setPrincipal(me)
      navigate(destination ?? (me.role === "citizen" ? "/app" : "/officer"))
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("demoUnavailable"))
    }
  }
  function rememberLandingText() {
    const text = landingText.trim()
    if (!text) return
    sessionStorage.setItem("nagarsuno.landingText", text)
  }
  function startCitizen(destination: string, keepText = false) {
    if (keepText) rememberLandingText()
    if (principal?.role === "citizen") {
      navigate(destination)
    } else if (principal?.role === "officer") {
      navigate("/officer")
    } else if (capabilities.data?.auth.demo_login) {
      void enter("citizen", destination)
    }
  }
  async function attach(file: File | null) {
    if (!file) return
    try {
      await savePendingEvidence(file)
      startCitizen("/app/report?intent=evidence", Boolean(landingText.trim()))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  const voice = capabilities.data?.voice
  const liveVoiceAvailable = Boolean(voice?.live_voice.available)
  const liveVisionAvailable = Boolean(capabilities.data?.vision.gemini_configured || capabilities.data?.semantic_matching?.image.available)
  const routingVerified = Boolean(capabilities.data?.routing.jurisdiction_verified)
  const submissionAvailable = Boolean(capabilities.data?.external_submission || capabilities.data?.submission?.available)
  const micLabel = dictation.recording ? t("stopAndTranscribe") : liveVoiceAvailable ? t("startLiveVoice") : t("liveVoiceUnavailable")
  function useMic() {
    if (!liveVoiceAvailable) {
      setError(t("liveVoiceUnavailable"))
      return
    }
    if (!principal) {
      setError(t("voiceSignInRequired"))
      return
    }
    void dictation.toggle()
  }
  const suggestions = [
    voice?.text.available ? t("textAvailable") : "",
    liveVoiceAvailable ? t("liveVoiceReady") : voice?.simulation.available ? t("liveMissing") : "",
    liveVisionAvailable ? t("visionLiveReady") : t("visionKeyless"),
    routingVerified ? t("routingVerified") : t("routingSimulated"),
    submissionAvailable ? t("externalReady") : t("externalExportReady"),
  ].filter(Boolean)
  return (
    <div className="min-h-screen bg-paper text-ink">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-4 sm:px-8">
        <p className="rounded-full bg-white px-4 py-2 text-lg font-semibold text-navy shadow-civic-sm">{t("product")}</p>
        <LanguageSelect />
      </header>
      <main id="content" className="mx-auto flex w-full max-w-6xl flex-col items-center px-4 pb-16 pt-6 sm:pt-10">
        <section className="contents lg:grid lg:w-full lg:grid-cols-[minmax(0,0.85fr)_minmax(360px,0.55fr)] lg:items-center lg:gap-5">
          <div className="order-1 grid w-full gap-4 sm:gap-5 lg:w-auto">
            <p className="w-fit rounded-full border border-line bg-white px-4 py-2 text-sm font-semibold text-teal shadow-civic-sm">{t("homeModeLabel")}</p>
            <h1 className="max-w-3xl text-5xl leading-[0.98] text-navy sm:text-6xl">{t("product")}</h1>
            <p className="max-w-2xl text-lg leading-relaxed text-muted sm:text-xl">{t("support")}</p>
          </div>
          <div className="order-3 mt-5 w-full rounded-civic-xl border border-line bg-white p-4 shadow-civic-md sm:p-5 lg:mt-0">
            <p className="text-sm font-semibold uppercase tracking-[0.16em] text-muted">{t("working")}</p>
            <ul className="mt-3 grid gap-2">
              {suggestions.map((item) => (
                <li key={item} className="flex items-start gap-3 text-left text-muted">
                  <span className="mt-1 grid h-5 w-5 shrink-0 place-items-center rounded bg-teal text-[10px] text-white" aria-hidden="true">◆</span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>
        <div className="order-2 mt-6 w-full max-w-3xl">
          <label className="sr-only" htmlFor="landing-report-text">{t("reportIssue")}</label>
          <div className="flex min-h-16 items-center gap-2 rounded-[2rem] border border-line bg-white px-3 py-2 shadow-civic-md sm:min-h-14 sm:rounded-full">
            <button type="button" className="grid h-10 w-10 shrink-0 place-items-center rounded-full text-ink hover:bg-soft-accent disabled:opacity-50" disabled={!principal && !capabilities.data?.auth.demo_login} onClick={() => setAttachmentsOpen((open) => !open)} aria-label={t("addEvidence")}>
              <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
            </button>
            <textarea id="landing-report-text" rows={1} className="min-h-12 flex-1 resize-none border-0 bg-transparent px-1 py-2 text-sm leading-snug text-ink outline-none placeholder:text-muted sm:min-h-10 sm:text-base" placeholder={t("homePromptPlaceholder")} value={landingText} onChange={(event) => setLandingText(event.target.value)} />
            <div className="flex shrink-0 items-center gap-2">
              <span className="hidden items-center gap-1 rounded-full px-2 py-1 text-sm text-muted sm:flex">
                {t("homeModeLabel")}
                <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true"><path d="m8 10 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </span>
              <button type="button" className="grid h-10 w-10 place-items-center rounded-full text-teal hover:bg-soft-accent disabled:opacity-50" disabled={!capabilities.data} onClick={useMic} aria-label={micLabel}>
                <VoiceActionIcon recording={dictation.recording} live={liveVoiceAvailable} />
              </button>
              {landingText.trim() ? <button type="button" className="grid h-10 w-10 place-items-center rounded-full bg-teal text-white disabled:opacity-50" disabled={!principal && !capabilities.data?.auth.demo_login} aria-label={t("sendAnswer")} onClick={() => startCitizen("/app", true)}>
                <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><path d="M12 18V6M7 11l5-5 5 5" fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
              </button> : null}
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
        </div>
        <div className="order-4 mt-6 flex w-full flex-col gap-3 sm:flex-row sm:flex-wrap sm:justify-center">
          {principal?.role === "citizen" ? <Link className="inline-flex min-h-11 items-center justify-center rounded-full bg-teal px-5 text-white" to="/app">{t("home")}</Link> : null}
          {principal?.role === "officer" ? <Link className="inline-flex min-h-11 items-center justify-center rounded-full bg-teal px-5 text-white" to="/officer">{t("officerDesk")}</Link> : null}
          {capabilities.data?.auth.demo_login ? (
            <>
              <Button type="button" onClick={() => void enter("citizen")}>{t("demoCitizen")}</Button>
              <Button type="button" tone="quiet" onClick={() => void enter("officer")}>{t("demoOfficer")}</Button>
            </>
          ) : null}
        </div>
        <div className="order-5 w-full"><Notice>{error}</Notice></div>
        <p className="order-6 mt-4 max-w-2xl text-center text-sm text-muted">{t("prototype")} {t("translationsNote")}</p>
      </main>
    </div>
  )
}

export function Missing() {
  const { t } = useTranslation()
  return <main className="grid min-h-screen place-items-center bg-paper px-5"><div className="grid w-full max-w-md gap-3 rounded-3xl bg-white p-8 text-center shadow-[0_8px_30px_rgba(17,24,39,0.06)]"><h1 className="text-3xl">{t("pageMissing")}</h1><Link to="/">{t("goHome")}</Link></div></main>
}
