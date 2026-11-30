import { useQuery } from "@tanstack/react-query"
import { ArrowRight, BellRing, Building2, MessageCircle } from "lucide-react"
import { useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router-dom"
import { PromptSuggestion } from "@/components/kit/prompt-suggestion"
import { useAuth } from "../../auth"
import { VoiceComposer } from "../../components/civic"
import { LanguageSelect, Notice } from "../../components/ui"
import type { Capabilities, Principal } from "../../domain"
import { currentInterfaceLanguage } from "../../i18n"
import { ApiError, adoptSession, api, type SessionResponse } from "../../services/api"
import { savePendingEvidence } from "../../services/pendingEvidence"
import { startReport } from "../report/start"

function useCapabilities() {
  return useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
}

const DEMO_GROUP_KEY = "nagarsuno.demo_group_id"

function demoGroupId(): string {
  const stored = localStorage.getItem(DEMO_GROUP_KEY)
  if (stored && stored.length >= 8 && stored.length <= 64) return stored
  const created = crypto.randomUUID()
  localStorage.setItem(DEMO_GROUP_KEY, created)
  return created
}

export function Landing() {
  const { t, i18n } = useTranslation()
  const capabilities = useCapabilities()
  const principal = useAuth((state) => state.principal)
  const setPrincipal = useAuth((state) => state.setPrincipal)
  const navigate = useNavigate()
  const photoInput = useRef<HTMLInputElement>(null)
  const [error, setError] = useState("")
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const demo = Boolean(capabilities.data?.auth.demo_login)
  const imageAccept = (capabilities.data?.evidence.media_types ?? []).filter((type) => type.startsWith("image/")).join(",")

  async function signIn(persona: "citizen" | "officer"): Promise<Principal> {
    adoptSession(await api<SessionResponse>("/api/v1/auth/demo", { method: "POST", body: JSON.stringify({ persona, group_id: demoGroupId() }) }))
    const me = await api<Principal>("/api/v1/users/me")
    setPrincipal(me)
    return me
  }
  async function enter(persona: "citizen" | "officer") {
    setError("")
    try {
      const me = await signIn(persona)
      navigate(me.role === "citizen" ? "/app" : "/officer")
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("demoUnavailable"))
    }
  }
  async function begin(words = text) {
    if (busy) return
    setError("")
    if (principal?.role && principal.role !== "citizen") { navigate("/officer"); return }
    if (!principal && !demo) { setError(t("demoUnavailable")); return }
    setBusy(true)
    try {
      if (!principal) await signIn("citizen")
      const id = await startReport({ text: words, language: currentInterfaceLanguage(i18n.resolvedLanguage ?? i18n.language) })
      navigate(`/app/report/${id}`)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("c_somethingWrong"))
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
  const steps = [
    { icon: MessageCircle, title: t("c_how1Title"), body: t("c_how1") },
    { icon: Building2, title: t("c_how2Title"), body: t("c_how2") },
    { icon: BellRing, title: t("c_how3Title"), body: t("c_how3") },
  ]
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3 px-4 py-4 sm:px-6">
        <p className="inline-flex items-center gap-2.5">
          <span className="dusk-gradient grain size-8 rounded-full shadow-civic-sm" aria-hidden="true" />
          <span className="font-display text-xl font-semibold text-plum">{t("product")}</span>
        </p>
        <LanguageSelect />
      </header>
      <main id="content" className="mx-auto grid w-full max-w-6xl gap-10 px-4 pb-16 sm:px-6">
        <section className="dusk-gradient grain relative overflow-hidden rounded-[2.25rem] px-5 pb-6 pt-12 shadow-civic-lg sm:px-12 sm:pb-12 sm:pt-20">
          <div className="rise mx-auto max-w-4xl text-center">
            <p className="type-eyebrow text-[#f6dcc0]">{t("c_heroEyebrow")}</p>
            <h1 className="type-hero mt-4 text-[#fff6ec]">{t("c_heroTitle")}</h1>
            <p className="type-lead mx-auto mt-5 max-w-3xl text-[#fbe9da]">{t("c_heroLead")}</p>
          </div>
          <div className="glass rise mx-auto mt-10 max-w-4xl rounded-[2rem] p-3 shadow-civic-lg sm:p-4" style={{ animationDelay: "120ms" }}>
            <VoiceComposer
              value={text}
              onChange={setText}
              onSubmit={() => void begin()}
              onVoiceSubmit={(words) => void begin(words)}
              label={t("reportIssue")}
              placeholder={t("c_placeholder")}
              serverVoice={Boolean(capabilities.data?.voice.live_voice.available)}
              signedIn={Boolean(principal)}
              ensureSignedIn={demo ? async () => { if (!principal) await signIn("citizen") } : undefined}
              busy={busy}
              disabled={!capabilities.data}
              onError={setError}
              onPhoto={imageAccept ? () => photoInput.current?.click() : undefined}
            />
            <input ref={photoInput} className="sr-only" type="file" accept={imageAccept} capture="environment" tabIndex={-1} aria-hidden="true" onChange={(event) => void attach(event.target.files?.[0] ?? null)} />
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2 px-1 text-center">
              <span className="text-sm font-semibold text-muted">{t("c_examples")}:</span>
              {[t("c_example1"), t("c_example2"), t("c_example3")].map((example) => (
                <PromptSuggestion key={example} size="sm" className="h-auto min-h-9 whitespace-normal border-line bg-surface/70 px-3.5 py-1.5 text-left text-sm font-normal text-ink hover:bg-peach" onClick={() => setText(example)}>
                  {example}
                </PromptSuggestion>
              ))}
            </div>
          </div>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            {principal?.role === "citizen" ? <Link className="inline-flex min-h-12 items-center gap-2 rounded-full bg-[#fff6ec] px-6 font-semibold text-plum" to="/app">{t("c_myComplaints")}<ArrowRight className="size-5" aria-hidden="true" /></Link> : null}
            {principal?.role && principal.role !== "citizen" ? <Link className="inline-flex min-h-12 items-center gap-2 rounded-full bg-[#fff6ec] px-6 font-semibold text-plum" to="/officer">{t("officerDesk")}<ArrowRight className="size-5" aria-hidden="true" /></Link> : null}
          </div>
        </section>

        <div className="mx-auto max-w-xl"><Notice>{error}</Notice></div>

        <section aria-labelledby="how-title" className="grid gap-5">
          <h2 id="how-title" className="type-section text-plum">{t("c_howTitle")}</h2>
          <ol className="grid gap-4 md:grid-cols-3">
            {steps.map((step, index) => (
              <li key={step.title} className="rise relative overflow-hidden rounded-civic-xl border border-line bg-surface p-6 shadow-civic-sm" style={{ animationDelay: `${index * 90}ms` }}>
                <span className="font-display absolute -right-2 -top-6 text-[7rem] leading-none text-mist-deep" aria-hidden="true">{index + 1}</span>
                <span className="dusk-gradient grain relative grid size-12 place-items-center rounded-2xl text-white shadow-civic-sm"><step.icon className="size-6" aria-hidden="true" /></span>
                <h3 className="type-card relative mt-5 text-plum">{step.title}</h3>
                <p className="relative mt-2 text-muted">{step.body}</p>
              </li>
            ))}
          </ol>
        </section>

        {demo ? (
          <section className="flex flex-col gap-3 rounded-civic-xl border border-dashed border-interactive-border bg-surface/60 p-5 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-muted">{t("c_honest")}</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="inline-flex min-h-11 items-center rounded-full bg-plum px-5 font-semibold text-white" onClick={() => void enter("citizen")}>{t("demoCitizen")}</button>
              <button type="button" className="inline-flex min-h-11 items-center rounded-full border border-line bg-surface px-5 font-semibold text-ink" onClick={() => void enter("officer")}>{t("demoOfficer")}</button>
            </div>
          </section>
        ) : <p className="text-sm text-muted">{t("c_honest")}</p>}
      </main>
    </div>
  )
}

export function Missing() {
  const { t } = useTranslation()
  return <main className="dawn-gradient grid min-h-screen place-items-center px-5"><div className="grid w-full max-w-md gap-4 rounded-civic-xl border border-line bg-surface p-8 text-center shadow-civic-md"><h1 className="type-section text-plum">{t("pageMissing")}</h1><Link className="inline-flex min-h-12 items-center justify-center rounded-full bg-plum px-6 font-semibold text-white" to="/">{t("goHome")}</Link></div></main>
}
