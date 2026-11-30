import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ComponentPropsWithoutRef, type ReactNode } from "react"
import { Languages, LoaderCircle, type LucideIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { useTranslation } from "react-i18next"
import { Link, NavLink, useLocation } from "react-router-dom"
import { codeLabel, textValue } from "./form"
import { currentInterfaceLanguage, interfaceLanguages } from "../i18n"
import type { PhotoCapture, RoutingPreview } from "../domain"
import { apiBlob } from "../services/api"

export function StatusLine({ code, officer = false }: { code?: string | null; officer?: boolean }) {
  const { t } = useTranslation()
  const specific = officer && code ? t(`officer_status_${code}`, { defaultValue: "" }) : ""
  const label = specific || textValue(t, code)
  return (
    <span className="inline-flex min-h-8 max-w-full items-center gap-2 rounded-full bg-soft-accent px-3 py-1 text-sm leading-snug text-ink">
      <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-teal" aria-hidden="true" />
      <span className="min-w-0 whitespace-normal break-words">{label}</span>
    </span>
  )
}

export function DecisionLine({ decision }: { decision?: { assessment_version: number; decision: string; comment: string } | null }) {
  const { t } = useTranslation()
  if (!decision) return null
  return <p>{t("recordedDecisions")}: {t("version")} {decision.assessment_version} · <StatusLine code={decision.decision} /> — {decision.comment}</p>
}

export function Notice({ children }: { children: string }) {
  if (!children) return null
  return <p role="alert" className="rounded-2xl border border-critical/20 bg-[#fdf0ee] px-4 py-3 font-semibold text-critical">{children}</p>
}

export function Button(props: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: "quiet" | "critical" }) {
  const { tone: requested, className, ...rest } = props
  const tone = requested === "quiet" ? "border border-line bg-surface text-ink shadow-civic-sm hover:border-interactive-border" : requested === "critical" ? "bg-critical text-white shadow-civic-md" : "bg-plum text-white shadow-civic-md hover:bg-plum-soft"
  return <button {...rest} className={cn("inline-flex min-h-12 items-center justify-center gap-2 rounded-full px-6 font-semibold transition active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50", tone, className)}>{props.children}</button>
}

export function VoiceActionIcon({ recording = false, live = false, className = "h-5 w-5" }: { recording?: boolean; live?: boolean; className?: string }) {
  if (recording) return <span className="h-3.5 w-3.5 rounded-sm bg-current" data-voice-icon="recording" aria-hidden="true" />
  if (live) {
    return (
      <svg viewBox="0 0 24 24" className={className} data-voice-icon="live" aria-hidden="true">
        <rect x="9" y="4" width="6" height="10" rx="3" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <path d="M7 11a5 5 0 0 0 10 0M12 16v4" fill="none" stroke="currentColor" strokeWidth="1.6" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 24 24" className={className} data-voice-icon="guided" aria-hidden="true">
      <path d="M5 6h9a5 5 0 0 1 0 10H9" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9 12h10M15 8l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function Surface({ children, className = "", ...rest }: { children: ReactNode; className?: string } & Omit<ComponentPropsWithoutRef<"section">, "className" | "children">) {
  return <section {...rest} className={cn("min-w-0 overflow-x-clip rounded-civic-xl border border-line bg-surface shadow-civic-md", className)}>{children}</section>
}

function EmptyMark() {
  return (
    <svg viewBox="0 0 160 120" className="h-28 w-36 text-[#c5c8d0]" aria-hidden="true">
      <circle cx="118" cy="22" r="3" fill="currentColor" />
      <path d="M128 38l4 4M34 28l3 5M28 40l6-2" stroke="currentColor" strokeWidth="1.5" fill="none" />
      <circle cx="80" cy="58" r="36" fill="#f4f5f7" />
      <rect x="52" y="40" width="56" height="36" rx="6" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M60 52h8M74 50c4 0 6 3 6 6s-2 6-6 6" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <rect x="86" y="48" width="14" height="3" rx="1" fill="currentColor" />
      <rect x="86" y="55" width="10" height="3" rx="1" fill="currentColor" />
      <path d="M72 76h16v6H72z" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M104 62h16a8 8 0 0 1 8 8v6H108a8 8 0 0 1-8-8v-2" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M112 70h8" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  )
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <Surface>
      <div className="flex items-center gap-3 border-b border-line px-5 py-4">
        <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true"><rect x="3" y="5" width="18" height="12" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M8 20h8" stroke="currentColor" strokeWidth="1.6" /></svg>
        <h2 className="text-lg">{title}</h2>
      </div>
      <div className="grid justify-items-center gap-3 px-6 py-14 text-center">
        <EmptyMark />
        <p className="max-w-xs text-muted">{message}</p>
      </div>
    </Surface>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid min-w-0 gap-1"><span>{label}</span>{children}</label>
}

export function LanguageSelect() {
  const { i18n, t } = useTranslation()
  const holder = useRef<HTMLDetailsElement | null>(null)
  const current = currentInterfaceLanguage(i18n.resolvedLanguage ?? i18n.language)
  const currentLabel = interfaceLanguages.find((language) => language.code === current)?.label ?? interfaceLanguages[0].label

  function choose(code: (typeof interfaceLanguages)[number]["code"]) {
    void i18n.changeLanguage(code)
    if (holder.current) holder.current.open = false
  }
  return (
    <details ref={holder} className="relative">
      <summary
        className={cn(
          "flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-full border border-line bg-surface/80 px-3 text-sm font-semibold text-ink shadow-civic-sm transition marker:content-none [&::-webkit-details-marker]:hidden",
          "focus-visible:outline-none focus-visible:shadow-civic-md",
          "active:scale-[0.98]",
        )}
        aria-label={t("interfaceLanguage")}
      >
        <Languages className="size-4 text-ember" aria-hidden="true" />
        <span className="max-w-[9.5rem] truncate">{currentLabel}</span>
        <svg viewBox="0 0 24 24" className="ml-1 size-4 text-muted" aria-hidden="true"><path d="m7 10 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </summary>
      <div className="absolute right-0 z-50 mt-2 w-72 max-w-[calc(100vw-2rem)] rounded-civic-lg border border-line bg-surface p-2 shadow-civic-lg">
        <p className="px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-muted">{t("interfaceLanguage")}</p>
        <div role="radiogroup" aria-label={t("interfaceLanguageOptions")} className="grid gap-2 p-1">
          {interfaceLanguages.map((language) => {
            const checked = language.code === current
            return (
              <button
                key={language.code}
                type="button"
                role="radio"
                aria-checked={checked}
                onClick={() => choose(language.code)}
                className={cn(
                  "flex min-h-12 w-full items-center justify-between gap-4 rounded-civic-lg border border-transparent px-3 py-2 text-left transition",
                  checked ? "bg-peach text-ink" : "hover:bg-secondary text-ink",
                  "focus-visible:outline-none focus-visible:shadow-civic-md",
                )}
              >
                <span className="grid gap-0.5">
                  <span className="text-base font-semibold leading-tight">{language.label}</span>
                  <span className="text-sm text-muted">{checked ? t("working") : t("startHere")}</span>
                </span>
                <span
                  aria-hidden="true"
                  className={cn(
                    "relative h-8 w-14 shrink-0 rounded-full border border-line bg-secondary p-1 shadow-civic-sm transition",
                    checked ? "bg-ember/90" : "bg-secondary",
                  )}
                >
                  <span
                    className={cn(
                      "absolute left-1 top-1 grid size-6 place-items-center rounded-full bg-surface text-[0.7rem] font-bold text-ink shadow-civic-sm transition-transform",
                      checked ? "translate-x-6" : "translate-x-0",
                    )}
                  >
                    {language.code.toUpperCase()}
                  </span>
                </span>
              </button>
            )
          })}
        </div>
      </div>
    </details>
  )
}

export function PrivateImage({ path, alt }: { path: string; alt: string }) {
  const { t } = useTranslation()
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    let objectUrl = ""
    apiBlob(path).then((blob) => {
      objectUrl = URL.createObjectURL(blob)
      if (active) setUrl(objectUrl)
    }).catch(() => { if (active) setFailed(true) })
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [path])
  if (failed) return <p>{t("unavailable")}</p>
  if (!url) return <p className="flex items-center gap-2 text-muted"><LoaderCircle className="size-4 animate-spin" aria-hidden="true" />{t("loading")}</p>
  return <img src={url} alt={alt} className="max-h-80 w-full rounded-2xl bg-surface object-contain" />
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value)
}

export function CaptureList({ capture }: { capture?: PhotoCapture | null }) {
  const { t } = useTranslation()
  if (!capture) return null
  const rows: { name: string; value: string }[] = []
  if (finite(capture.latitude) && finite(capture.longitude)) {
    rows.push({ name: t("latitude"), value: String(capture.latitude) })
    rows.push({ name: t("longitude"), value: String(capture.longitude) })
  }
  if (finite(capture.horizontal_accuracy_m)) rows.push({ name: t("horizontalAccuracy"), value: String(capture.horizontal_accuracy_m) })
  if (finite(capture.altitude_m)) rows.push({ name: t("altitude"), value: String(capture.altitude_m) })
  if (finite(capture.heading_degrees)) {
    const reference = typeof capture.heading_reference === "string" ? codeLabel(t, "heading", capture.heading_reference) : ""
    rows.push({ name: t("heading"), value: [String(capture.heading_degrees), reference].filter(Boolean).join(" · ") })
  }
  if (typeof capture.captured_at === "string" && capture.captured_at) rows.push({ name: t("capturedAt"), value: capture.captured_at })
  const camera = [capture.camera_make, capture.camera_model].filter((part): part is string => typeof part === "string" && part.length > 0).join(" ")
  if (camera) rows.push({ name: t("camera"), value: camera })
  if (rows.length === 0) return null
  return (
    <div className="grid gap-2">
      <h4 className="text-base">{t("photoMetadata")}</h4>
      {finite(capture.latitude) && finite(capture.longitude) ? <p className="text-muted">{t("captureDoesNotConfirm")}</p> : null}
      <dl className="overflow-hidden rounded-2xl bg-[#f6f7f9]">
        {rows.map((row) => (
          <div key={row.name} className="grid gap-1 px-4 py-3 sm:grid-cols-[minmax(0,220px)_1fr]">
            <dt className="text-muted">{row.name}</dt>
            <dd className="min-w-0 break-all">{row.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

// shortLabel: what the phone tab bar shows next to its badge; label stays the accessible name.
export type FrameLink = { to: string; label: string; shortLabel?: string; end?: boolean; icon?: LucideIcon; badge?: number }

export function AppFrame({ title, home, links, menu, children }: { title: string; home: string; links: FrameLink[]; menu?: { label: string; detail?: string; items: { to: string; label: string; end?: boolean }[]; signOut: string; onSignOut: () => void }; children: ReactNode }) {
  const { t } = useTranslation()
  const location = useLocation()
  const tabbed = links.filter((link) => link.icon)
  const headerRef = useRef<HTMLElement | null>(null)
  useEffect(() => {
    const node = headerRef.current
    if (!node || typeof ResizeObserver === "undefined") return
    const root = document.documentElement
    const apply = () => {
      root.style.setProperty("--nagarsuno-header-height", `${Math.ceil(node.getBoundingClientRect().height)}px`)
    }
    apply()
    const observer = new ResizeObserver(() => apply())
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  return (
    <div className="min-h-screen bg-canvas">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-surface focus:px-4 focus:py-2">{t("skip")}</a>
      <header ref={headerRef} className="glass sticky top-0 z-30 border-x-0 border-t-0 border-b border-line/70">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-2 px-3 py-3 sm:gap-3 sm:px-6">
          <Link to={home} className="inline-flex min-h-11 min-w-0 items-center gap-2" aria-label={title}>
            <span className="dusk-gradient grain size-8 rounded-full shadow-civic-sm" aria-hidden="true" />
            <span className="font-display truncate text-lg font-semibold tracking-tight text-plum sm:text-xl">{title}</span>
          </Link>
          {links.length > 0 ? (
            <nav className="hidden items-center gap-1 md:flex" aria-label={title}>
              {links.map((link) => (
                <NavLink key={link.to} to={link.to} end={link.end} className={({ isActive }) => cn("inline-flex min-h-11 items-center gap-2 whitespace-nowrap rounded-full px-4 text-[0.95rem] font-semibold transition", isActive ? "bg-plum text-white" : "text-muted hover:bg-secondary hover:text-ink")}>
                  {link.icon ? <link.icon className="size-[1.1rem]" aria-hidden="true" /> : null}
                  {link.label}
                </NavLink>
              ))}
            </nav>
          ) : null}
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <LanguageSelect />
            {menu ? (
              <details key={location.pathname} className="relative">
                <summary className="flex min-h-11 cursor-pointer list-none items-center rounded-full border border-line bg-surface px-3 text-sm font-semibold sm:px-4 text-ink shadow-civic-sm marker:content-none [&::-webkit-details-marker]:hidden">{menu.label}</summary>
                <div className="absolute right-0 z-40 mt-2 w-72 max-w-[calc(100vw-2rem)] rounded-civic-lg border border-line bg-surface p-2 shadow-civic-lg">
                  {menu.detail ? <p className="break-words px-3 py-2 text-sm text-muted">{menu.detail}</p> : null}
                  {menu.items.map((item) => (
                    <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => cn("flex min-h-11 items-center rounded-2xl px-3 text-[0.95rem]", isActive ? "bg-peach text-ink" : "text-muted hover:bg-secondary hover:text-ink")}>{item.label}</NavLink>
                  ))}
                  <button type="button" className="flex min-h-11 w-full items-center rounded-2xl px-3 text-left text-[0.95rem] text-muted hover:bg-secondary hover:text-ink" onClick={menu.onSignOut}>{menu.signOut}</button>
                </div>
              </details>
            ) : null}
          </div>
        </div>
      </header>
      <main id="content" className={cn("mx-auto w-full min-w-0 max-w-6xl px-4 py-6 sm:px-6 sm:py-8", tabbed.length ? "pb-32 md:pb-16" : "pb-16")}>{children}</main>
      {tabbed.length > 0 ? (
        <nav className="glass fixed inset-x-0 bottom-0 z-30 border-x-0 border-b-0 border-t border-line/70 pb-[env(safe-area-inset-bottom)] md:hidden" aria-label={`${title} ·`}>
          <ul className="mx-auto grid max-w-lg" style={{ gridTemplateColumns: `repeat(${tabbed.length}, minmax(0, 1fr))` }}>
            {tabbed.map((link) => (
              <li key={link.to}>
                <NavLink to={link.to} end={link.end} aria-label={link.label} className={({ isActive }) => cn("relative flex min-h-16 flex-col items-center justify-center gap-1 text-xs font-semibold", isActive ? "text-ember" : "text-muted")}>
                  {link.icon ? <link.icon className="size-6" aria-hidden="true" /> : null}
                  <span className="max-w-full truncate px-1" aria-hidden="true">{link.shortLabel ?? link.label}</span>
                  {link.badge ? <span aria-hidden="true" className="tabular absolute left-[calc(50%+0.35rem)] top-1.5 grid min-w-5 place-items-center rounded-full bg-ember px-1 text-[0.7rem] text-white">{link.badge > 99 ? "99+" : link.badge}</span> : null}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
    </div>
  )
}

export function RuleTrace({ routing }: { routing?: Pick<RoutingPreview, "ruleset_id" | "rules_version" | "rules_hash"> | null }) {
  const { t } = useTranslation()
  if (!routing) return null
  return (
    <>
      {routing.ruleset_id ? <p>{t("field_ruleset_id")}: {routing.ruleset_id}</p> : null}
      {routing.rules_version ? <p>{t("field_rules_version")}: {routing.rules_version}</p> : null}
      {routing.rules_hash ? <p className="break-all">{t("field_rules_hash")}: {routing.rules_hash}</p> : null}
    </>
  )
}

export function ResponsibilityList({ routing }: { routing?: RoutingPreview | null }) {
  const { t } = useTranslation()
  if (!routing) return null
  const sourceMap = new Map((routing.sources ?? []).map((source) => [source.id, source] as const))
  const sourceBacked = routing.mode === "source_backed_rules"
  return (
    <div className="grid gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="serif text-xl">{t("routingTitle")}</h3>
        {sourceBacked ? <span className="rounded-full bg-[#edf8f4] px-3 py-1 text-sm text-teal">{t("sourceBackedRouting")}</span> : null}
      </div>
      {routing.review_required ? <p>{t("reviewRequired")}</p> : null}
      {routing.source ? <p>{routing.source}</p> : null}
      {routing.jurisdiction_verified === false ? <p>{t("jurisdictionUnverified")}</p> : null}
      <ul className="grid w-full items-start gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(100%,22rem),1fr))] [&>*]:min-w-0">
        {(routing.candidates ?? []).map((candidate) => {
          const sources = (candidate.source_ids ?? []).map((sourceId) => sourceMap.get(sourceId)?.title ?? sourceId)
          return (
            <li key={candidate.rule_id} className="grid min-w-0 content-start gap-2 rounded-2xl bg-[#f6f7f9] px-4 py-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <p className="min-w-0 break-words font-semibold text-ink">{candidate.agency}</p>
              </div>
              <p className="min-w-0 break-words text-ink">{candidate.reason}</p>
              {(candidate.official_channels?.length || sources.length || candidate.uncertainty) ? (
                <dl className="grid gap-1 text-sm">
                  {candidate.official_channels?.length ? (
                    <div className="grid gap-0.5 sm:grid-cols-[minmax(0,12rem)_1fr]">
                      <dt className="text-muted">{t("officialChannels")}</dt>
                      <dd className="min-w-0 break-words text-ink">{candidate.official_channels.join(", ")}</dd>
                    </div>
                  ) : null}
                  {sources.length ? (
                    <div className="grid gap-0.5 sm:grid-cols-[minmax(0,12rem)_1fr]">
                      <dt className="text-muted">{t("routingSourceIds")}</dt>
                      <dd className="min-w-0 break-words text-ink">{sources.join(", ")}</dd>
                    </div>
                  ) : null}
                  {candidate.uncertainty ? (
                    <div className="grid gap-0.5 sm:grid-cols-[minmax(0,12rem)_1fr]">
                      <dt className="text-muted">{t("routingUncertainty")}</dt>
                      <dd className="min-w-0 break-words text-ink">{candidate.uncertainty}</dd>
                    </div>
                  ) : null}
                </dl>
              ) : null}
            </li>
          )
        })}
      </ul>
      <ul>{(routing.limitations ?? []).map((item) => <li key={item} className="text-muted">{item}</li>)}</ul>
    </div>
  )
}

export function DimensionList({ dimensions, officer = false }: { dimensions?: { lifecycle: string; administrative_outcome: string; evidence_assessment: string; citizen_verification: string; escalation: string; physical_resolution_established: boolean; latest_check_cited?: boolean | null }; officer?: boolean }) {
  const { t } = useTranslation()
  if (!dimensions) return null
  const rows = [
    [t("caseStatus"), textValue(t, dimensions.lifecycle)],
    [t("officialResponse"), textValue(t, dimensions.administrative_outcome)],
    [t("evidenceState"), textValue(t, dimensions.evidence_assessment)],
    [officer ? t("citizenVerification") : t("verificationState"), textValue(t, dimensions.citizen_verification)],
    [t("escalationState"), textValue(t, dimensions.escalation)],
    ...(typeof dimensions.latest_check_cited === "boolean" ? [[t("latestCheckCited"), dimensions.latest_check_cited ? t("yes") : t("no")]] : []),
    [t("physicalResolution"), dimensions.physical_resolution_established ? t("yes") : t("no")],
  ]
  return (
    <dl className="overflow-hidden rounded-2xl bg-[#f6f7f9]">
      {rows.map(([name, value]) => (
        <div key={name} className="grid gap-1 px-4 py-3 sm:grid-cols-[minmax(0,220px)_1fr]">
          <dt className="text-muted">{name}</dt>
          <dd className="min-w-0">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
