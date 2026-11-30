import { ArrowLeft, BellRing, Building2, CircleCheck, Hourglass, LoaderCircle, MapPin, ThumbsDown, ThumbsUp } from "lucide-react"
import { useState } from "react"
import { useTranslation } from "react-i18next"
import { Link } from "react-router-dom"
import { cn } from "@/lib/utils"
import { CategoryBadge, JourneyTracker, ListenButton } from "../../components/civic"
import { control } from "../../components/form"
import { Notice } from "../../components/ui"
import type { CaseDetail, Resolution } from "../../domain"
import { ApiError, api } from "../../services/api"
import { journey, nextStepFromStatus } from "../citizen/journey"

/**
 * Plain-language top of the complaint page for citizens: where it is, what
 * happens next, and — when the office says work is done — a big Yes/No.
 */
export function CitizenSummary({ data, resolution, onDecided }: { data: CaseDetail; resolution: Resolution | null | undefined; onDecided: () => Promise<void> }) {
  const { t } = useTranslation()
  const [choice, setChoice] = useState<"feedback" | "dispute" | null>(null)
  const [comment, setComment] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const step = nextStepFromStatus(data.status)
  const state = journey(step)
  const agencies = [...new Set([...(data.routing_snapshot?.candidates ?? []).map((item) => item.agency), ...data.tasks.map((task) => task.agency)].filter(Boolean))]
  const canDecide = state.needsYou && Boolean(resolution)

  async function decide(path: "feedback" | "dispute") {
    if (!resolution) return
    setBusy(true)
    setError("")
    try {
      const text = comment.trim() || (path === "feedback" ? t("c_yesFixed") : t("c_notFixed"))
      await api(`/api/v1/cases/${data.id}/${path}`, { method: "POST", body: JSON.stringify({ comment: text, assessment_version: resolution.version }) })
      setComment("")
      setChoice(null)
      await onDecided()
    } catch (caught) {
      setError(caught instanceof ApiError && caught.status === 409 ? t("staleApproval") : caught instanceof Error ? caught.message : t("c_somethingWrong"))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-5">
      <Link to="/app" className="inline-flex min-h-10 w-fit items-center gap-1.5 rounded-full px-2 font-semibold text-muted hover:bg-secondary hover:text-ink"><ArrowLeft className="size-4" aria-hidden="true" />{t("c_myComplaints")}</Link>
      <section className="dawn-gradient grain grid gap-5 overflow-hidden rounded-[2rem] border border-line p-5 sm:p-8">
        <div className="flex flex-wrap items-center gap-2">
          <CategoryBadge category={data.issue?.category} />
          <span className="text-sm text-muted">{t("notSent")}</span>
        </div>
        <h1 className="type-title break-words text-plum">{data.description}</h1>
        {data.issue?.location ? <p className="flex items-start gap-2 text-lg text-muted"><MapPin className="mt-1 size-5 shrink-0" aria-hidden="true" />{data.issue.location}</p> : null}
        <div className="grid gap-3 rounded-civic-lg border border-line bg-surface/80 p-4 sm:p-5">
          <h2 className="type-label text-ink">{t("c_whereIsIt")}</h2>
          <JourneyTracker reached={state.reached} tone={state.tone} />
          <div className={cn("flex items-start justify-between gap-3 rounded-2xl px-4 py-3", state.needsYou ? "bg-peach text-ember-dark" : state.tone === "good" ? "bg-sage text-forest" : "bg-secondary text-ink")}>
            <p className="flex items-start gap-2 text-lg font-semibold leading-snug">
              {state.needsYou ? <BellRing className="mt-1 size-5 shrink-0" aria-hidden="true" /> : state.tone === "good" ? <CircleCheck className="mt-1 size-5 shrink-0" aria-hidden="true" /> : <Hourglass className="mt-1 size-5 shrink-0" aria-hidden="true" />}
              {t(`c_next_${step}`)}
            </p>
            <ListenButton id="next-step" text={t(`c_next_${step}`)} className="shrink-0" />
          </div>
          {agencies.length > 0 ? (
            <div className="grid gap-1">
              <p className="text-sm font-semibold text-muted">{t("c_officeWorking")}</p>
              <ul className="grid gap-1">{agencies.map((agency) => <li key={agency} className="flex items-start gap-2 font-semibold text-ink"><Building2 className="mt-0.5 size-5 shrink-0 text-ember" aria-hidden="true" />{agency}</li>)}</ul>
            </div>
          ) : null}
        </div>
      </section>

      {canDecide ? (
        <section className="dusk-deep grain grid gap-4 rounded-[2rem] p-5 text-[#fff6ec] shadow-civic-lg sm:p-8" aria-labelledby="fixed-title">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 id="fixed-title" className="type-section">{t("c_isItFixed")}</h2>
              <p className="type-lead mt-1 text-[#fbe9da]">{t("c_isItFixedLead")}</p>
            </div>
            <ListenButton id="is-fixed" text={`${t("c_isItFixed")} ${t("c_isItFixedLead")}`} tone="dark" />
          </div>
          {resolution?.official_response ? <blockquote className="rounded-2xl bg-white/12 px-4 py-3 text-[#fff6ec]">“{resolution.official_response}”</blockquote> : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <button type="button" aria-pressed={choice === "feedback"} onClick={() => setChoice("feedback")} className={cn("flex min-h-20 items-center justify-center gap-3 rounded-civic-lg px-5 text-lg font-semibold transition", choice === "feedback" ? "bg-[#fff6ec] text-forest ring-4 ring-white/40" : "bg-white/15 text-white hover:bg-white/25")}>
              <ThumbsUp className="size-7" aria-hidden="true" />{t("c_yesFixed")}
            </button>
            <button type="button" aria-pressed={choice === "dispute"} onClick={() => setChoice("dispute")} className={cn("flex min-h-20 items-center justify-center gap-3 rounded-civic-lg px-5 text-lg font-semibold transition", choice === "dispute" ? "bg-[#fff6ec] text-critical ring-4 ring-white/40" : "bg-white/15 text-white hover:bg-white/25")}>
              <ThumbsDown className="size-7" aria-hidden="true" />{t("c_notFixed")}
            </button>
          </div>
          {choice ? (
            <div className="grid gap-3 rounded-civic-lg bg-surface p-4 text-ink">
              <label className="grid gap-2">
                <span className="type-label">{t("yourComment")}</span>
                <textarea className={`${control} min-h-24 py-3`} value={comment} onChange={(event) => setComment(event.target.value)} />
              </label>
              <button type="button" disabled={busy} onClick={() => void decide(choice)} className="inline-flex min-h-12 w-fit items-center gap-2 rounded-full bg-plum px-6 font-semibold text-white">
                {busy ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : null}
                {choice === "feedback" ? t("issueResolved") : t("issueRemains")}
              </button>
              <Notice>{error}</Notice>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  )
}
