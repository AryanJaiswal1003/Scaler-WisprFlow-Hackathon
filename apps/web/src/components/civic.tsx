// Citizen-facing building blocks for NagarSuno's "Dusk" design system.
// Built on prompt-kit (PromptInput) and Watermelon UI (StepIndicator) and
// written for first-time, low-literacy users: big targets, an icon on every
// choice, labelled buttons (never icon-only), and voice everywhere.
import {
  ArrowUp, Camera, CircleHelp, Construction, Droplets, Lamp, LoaderCircle, Mic, Recycle,
  Square, TrafficCone, Trash2, Volume2, VolumeX, Waves, Check, type LucideIcon,
} from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { motion } from "motion/react"
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { useTranslation } from "react-i18next"
import { PromptInput, PromptInputActions, PromptInputTextarea } from "@/components/kit/prompt-input"
import { cn } from "@/lib/utils"
import { JOURNEY_STAGES } from "@/features/citizen/journey"
import { recordVoiceConsent, say, speechSourceFor, useSpeak, useVoiceInput, type SpeechSource } from "@/services/voice"
import { api } from "@/services/api"
import type { Capabilities } from "@/domain"
import { voiceSession } from "@/features/report/voiceFirst"
import { codeLabel } from "./form"
import { relativeTime } from "@/features/report/human"

export const CATEGORY_ICONS: Record<string, LucideIcon> = {
  pothole: TrafficCone,
  road_damage: Construction,
  water_leak: Droplets,
  waterlogging: Waves,
  drainage: Recycle,
  sewage: Droplets,
  garbage: Trash2,
  streetlight: Lamp,
  other: CircleHelp,
}

const CATEGORY_TINTS: Record<string, string> = {
  pothole: "bg-[#fbe6d8] text-[#8f3a19]",
  road_damage: "bg-[#f4e3cf] text-[#7a4a14]",
  water_leak: "bg-[#dfeaf3] text-[#1f4f73]",
  waterlogging: "bg-[#dde8f0] text-[#22506e]",
  drainage: "bg-[#e4ece0] text-[#2f5b3f]",
  sewage: "bg-[#e8e2ef] text-[#5a4473]",
  garbage: "bg-[#e7ecdc] text-[#475c22]",
  streetlight: "bg-[#fbf0c9] text-[#7a5a05]",
  other: "bg-[#efe7df] text-[#4a3036]",
}

export function CategoryBadge({ category, className }: { category?: string | null; className?: string }) {
  const { t } = useTranslation()
  if (!category) return null
  const Icon = CATEGORY_ICONS[category] ?? CircleHelp
  return (
    <span className={cn("inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-sm font-semibold", CATEGORY_TINTS[category] ?? CATEGORY_TINTS.other, className)}>
      <Icon className="size-4" aria-hidden="true" />
      {codeLabel(t, "category", category)}
    </span>
  )
}

export function CategoryTiles({ categories, value, onChange, name = "category", legend }: { categories: string[]; value: string; onChange: (category: string) => void; name?: string; legend: string }) {
  const { t } = useTranslation()
  return (
    <fieldset className="grid gap-3">
      <legend className="type-label mb-3 text-ink">{legend}</legend>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {categories.map((category) => {
          const Icon = CATEGORY_ICONS[category] ?? CircleHelp
          const selected = value === category
          return (
            <label
              key={category}
              className={cn(
                "group relative flex min-h-28 cursor-pointer flex-col items-start justify-between gap-3 rounded-civic-lg border-2 bg-surface p-3.5 shadow-civic-sm transition",
                "has-[:focus-visible]:outline has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-ember/60",
                selected ? "border-plum shadow-civic-md" : "border-transparent hover:border-interactive-border",
              )}
            >
              <input className="sr-only" type="radio" name={name} value={category} checked={selected} onChange={() => onChange(category)} />
              <span className={cn("grid size-11 place-items-center rounded-2xl", CATEGORY_TINTS[category] ?? CATEGORY_TINTS.other)}>
                <Icon className="size-6" aria-hidden="true" />
              </span>
              <span className="grid gap-0.5">
                <span className="text-base font-semibold leading-tight text-ink">{codeLabel(t, "category", category)}</span>
                <span className="text-sm leading-snug text-muted">{t(`c_cathint_${category}`, { defaultValue: "" })}</span>
              </span>
              {selected ? (
                <motion.span layoutId={`${name}-check`} className="absolute right-3 top-3 grid size-7 place-items-center rounded-full bg-plum text-white" aria-hidden="true">
                  <Check className="size-4" />
                </motion.span>
              ) : null}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}

/** "Listen" button that reads a question aloud in the interface language. */
/** "3 hours ago" the way people say it; the exact date and time stay in the tooltip and markup. */
export function When({ value, className }: { value: string; className?: string }) {
  const { i18n } = useTranslation()
  const language = i18n.resolvedLanguage ?? "en"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return <time dateTime={value} title={date.toLocaleString(`${language}-IN`)} className={className}>{relativeTime(value, language)}</time>
}

/**
 * Says a helper turn out loud once (voice-first). A new `turnKey` means a new
 * turn; `onSpoken` runs when the device finished saying it.
 */
/** Whether the server can read this language aloud (Sarvam configured). */
export function useSpeechServer(language: string | undefined): boolean {
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities"), staleTime: 60_000 })
  const output = capabilities.data?.voice.speech_output
  return Boolean(output?.available && output.languages?.includes((language ?? "en").split("-")[0]))
}

/** Where this device gets a voice for the current language; null while checking. */
export function useSpeechSource(): SpeechSource | null {
  const { i18n } = useTranslation()
  const server = useSpeechServer(i18n.resolvedLanguage)
  const [source, setSource] = useState<SpeechSource | null>(null)
  useEffect(() => {
    let live = true
    void speechSourceFor(i18n.resolvedLanguage, server).then((found) => { if (live) setSource(found) })
    return () => { live = false }
  }, [i18n.resolvedLanguage, server])
  return source
}

/** Says `text` once per `turnKey`; `onSpoken` hears which turn finished, so a caller can ignore an older one. */
export function SpeakOnce({ text, turnKey, enabled, onSpoken }: { text: string; turnKey: string; enabled: boolean; onSpoken?: (turnKey: string) => void }) {
  const { i18n } = useTranslation()
  const server = useSpeechServer(i18n.resolvedLanguage)
  const said = useRef("")
  const done = useRef(onSpoken)
  done.current = onSpoken
  useEffect(() => {
    if (!enabled || !text || said.current === turnKey) return
    said.current = turnKey
    say(text, i18n.resolvedLanguage, (finished) => { if (finished) done.current?.(turnKey) }, { server })
  }, [enabled, i18n.resolvedLanguage, server, text, turnKey])
  return null
}

export function ListenButton({ id, text, className, tone = "light" }: { id: string; text: string; className?: string; tone?: "light" | "dark" }) {
  const { t, i18n } = useTranslation()
  const server = useSpeechServer(i18n.resolvedLanguage)
  const { supported, speakingId, speak } = useSpeak(i18n.resolvedLanguage, server)
  if (!supported || !text) return null
  const speaking = speakingId === id
  return (
    <button
      type="button"
      onClick={() => speak(id, text)}
      className={cn(
        "inline-flex min-h-9 items-center gap-1.5 rounded-full px-3 text-sm font-semibold transition",
        tone === "dark" ? "bg-white/12 text-white hover:bg-white/20" : "bg-secondary text-ink hover:bg-peach",
        className,
      )}
      aria-pressed={speaking}
    >
      {speaking ? <VolumeX className="size-4" aria-hidden="true" /> : <Volume2 className="size-4" aria-hidden="true" />}
      {speaking ? t("c_stopReading") : t("c_listen")}
    </button>
  )
}

type ComposerProps = {
  value: string
  onChange: (value: string) => void
  onSubmit: () => void
  placeholder: string
  /** Accessible name of the text box. */
  label: string
  serverVoice: boolean
  policyVersion?: string
  /** Record consent before opening the mic (false on the public landing page). */
  signedIn?: boolean
  busy?: boolean
  disabled?: boolean
  onError: (message: string) => void
  onPhoto?: () => void
  photoLabel?: string
  tone?: "light" | "dark"
  sendLabel?: string
  children?: ReactNode
  /**
   * Voice-first: a big "Tap and speak" button comes first, and when the person
   * stops talking their words are sent with this (no Send tap needed).
   */
  onVoiceSubmit?: (text: string) => void
  /** Each change starts listening without a tap (hands-free, after the helper spoke). */
  listenToken?: number
  /** Only the big speak button, no text box (for steps answered by tapping a picture). */
  voiceOnly?: boolean
  /** Signs a visitor in when listening needs the server (it must record consent and transcribe for an account). */
  ensureSignedIn?: () => Promise<void>
}

export function VoiceComposer({ value, onChange, onSubmit, placeholder, label, serverVoice, policyVersion, signedIn = true, busy = false, disabled = false, onError, onPhoto, photoLabel, tone = "light", sendLabel, children, onVoiceSubmit, listenToken, voiceOnly = false, ensureSignedIn }: ComposerProps) {
  const { t, i18n } = useTranslation()
  const append = useCallback((text: string) => onChange([value.trim(), text.trim()].filter(Boolean).join(" ")), [onChange, value])
  const beforeStart = useCallback(async () => {
    if (!signedIn && serverVoice && ensureSignedIn) await ensureSignedIn()
    else if (!signedIn) return  // the browser's own recognition needs no account
    await recordVoiceConsent(policyVersion)
  }, [ensureSignedIn, policyVersion, serverVoice, signedIn])
  // What was already typed when listening began; the spoken words are added to it.
  const typedBefore = useRef("")
  const voiceFirst = Boolean(onVoiceSubmit)
  const voice = useVoiceInput({
    serverAvailable: serverVoice,
    language: i18n.resolvedLanguage,
    beforeStart,
    onFinal: append,
    onError,
    messages: { unavailable: t("c_voiceUnavailable"), failed: t("c_voiceFailed"), denied: t("c_voiceDenied"), blocked: t("c_voiceBrowserBlocked") },
    silenceMs: voiceFirst ? 1800 : undefined,
    onEnd: (heard) => {
      if (!onVoiceSubmit || busy || disabled) return
      voiceSession.spoken = true
      onVoiceSubmit([typedBefore.current.trim(), heard].filter(Boolean).join(" "))
    },
  })
  const startListening = voice.start
  // Each token is one request to listen; a re-render must not reopen the microphone.
  const handledToken = useRef(listenToken ?? 0)
  useEffect(() => {
    if (!listenToken || disabled || handledToken.current === listenToken) return
    handledToken.current = listenToken
    typedBefore.current = ""
    void startListening()
  }, [disabled, listenToken, startListening])
  const dark = tone === "dark"
  const canSend = value.trim().length > 0 && !busy && !disabled
  const submitTyped = () => { if (!canSend) return; voiceSession.spoken = false; onSubmit() }
  const tapMic = () => { if (!voice.listening) typedBefore.current = value; void voice.toggle() }
  if (voiceOnly && voice.engine === "none") return null
  const shown = voice.listening && voice.interim ? [value.trim(), voice.interim].filter(Boolean).join(" ") : value
  return (
    <div className="grid min-w-0 gap-2">
      {voiceFirst && voice.engine !== "none" ? (
        <div className="grid gap-2">
          <button
            type="button"
            onClick={tapMic}
            disabled={disabled || busy || voice.transcribing}
            aria-pressed={voice.listening}
            className={cn(
              "relative flex min-h-16 w-full items-center justify-center gap-3 rounded-full px-6 text-lg font-semibold shadow-civic-md transition disabled:opacity-50",
              voice.listening ? "bg-ember text-white ring-8 ring-ember/25 motion-safe:animate-pulse" : dark ? "bg-[#fff6ec] text-plum hover:bg-white" : "bg-ember text-white hover:bg-ember-dark",
            )}
          >
            <span className={cn("grid size-11 place-items-center rounded-full", voice.listening || !dark ? "bg-white/20" : "bg-peach")} aria-hidden="true">
              {voice.listening ? <Square className="size-5 fill-current" /> : voice.transcribing ? <LoaderCircle className="size-6 animate-spin" /> : <Mic className="size-6" />}
            </span>
            {voice.listening ? t("c_tapWhenDone") : voice.transcribing ? t("c_transcribing") : t("c_tapToSpeak")}
          </button>
          <p role={voice.listening ? "status" : undefined} className={cn("text-center text-sm", dark ? "text-white/70" : "text-muted")}>{voice.listening ? t("c_listeningAuto") : voiceOnly ? t("c_orTapPicture") : t("c_orType")}</p>
        </div>
      ) : voiceFirst ? (
        <p className={cn("rounded-civic-lg px-4 py-3 text-sm font-semibold", dark ? "bg-white/10 text-[#fff6ec]" : "bg-peach text-ember-dark")}>{t("c_voiceNotHere")}</p>
      ) : null}
      {voiceOnly ? null : (
        <PromptInput
          value={shown}
          onValueChange={onChange}
          onSubmit={submitTyped}
          isLoading={busy}
          disabled={disabled}
          className={cn(
            "min-w-0 rounded-[1.75rem] border-2 p-2.5 shadow-civic-md transition",
            dark ? "border-white/10 bg-composer-control text-white" : "border-line bg-surface",
            voice.listening && "border-ember shadow-[0_0_0_6px_rgba(176,74,34,0.12)]",
          )}
        >
          <PromptInputTextarea
            aria-label={label}
            placeholder={voice.listening ? t("c_listening") : placeholder}
            readOnly={voice.listening}
            className={cn("min-h-14 w-full min-w-0 px-3 py-2 text-[1.0625rem] leading-relaxed", dark ? "text-white placeholder:text-white/45" : "text-ink placeholder:text-muted/80")}
          />
          {children}
          <PromptInputActions className="flex flex-wrap items-center justify-between gap-2 px-1 pt-2">
            <div className="flex flex-wrap items-center gap-2">
              {voice.engine !== "none" && !voiceFirst ? (
                <button
                  type="button"
                  onClick={() => void voice.toggle()}
                  disabled={disabled || voice.transcribing}
                  aria-pressed={voice.listening}
                  className={cn(
                    "inline-flex min-h-11 items-center gap-2 rounded-full px-4 font-semibold transition",
                    voice.listening ? "bg-ember text-white" : dark ? "bg-white/12 text-white hover:bg-white/20" : "bg-peach text-ember-dark hover:bg-[#f8d6c0]",
                  )}
                >
                  {voice.listening ? <Square className="size-4 fill-current" aria-hidden="true" /> : voice.transcribing ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <Mic className="size-5" aria-hidden="true" />}
                  {voice.listening ? t("c_stop") : t("c_speak")}
                </button>
              ) : null}
              {onPhoto ? (
                <button type="button" onClick={onPhoto} disabled={disabled} className={cn("inline-flex min-h-11 items-center gap-2 rounded-full px-4 font-semibold transition", dark ? "bg-white/12 text-white hover:bg-white/20" : "bg-secondary text-ink hover:bg-mist-deep")}>
                  <Camera className="size-5" aria-hidden="true" />
                  {photoLabel ?? t("c_photo")}
                </button>
              ) : null}
            </div>
            <button
              type="button"
              onClick={submitTyped}
              disabled={!canSend}
              aria-label={sendLabel ?? t("sendAnswer")}
              className={cn("inline-flex min-h-11 items-center gap-2 rounded-full px-5 font-semibold transition disabled:opacity-40", dark ? "bg-white text-plum" : "bg-plum text-white hover:bg-plum-soft")}
            >
              {busy ? <LoaderCircle className="size-5 animate-spin" aria-hidden="true" /> : <ArrowUp className="size-5" aria-hidden="true" />}
              {t("c_send")}
            </button>
          </PromptInputActions>
        </PromptInput>
      )}
      {voice.listening && !voiceFirst ? (
        <p role="status" className={cn("flex items-center gap-2 px-3 text-sm font-semibold", dark ? "text-white/80" : "text-ember-dark")}>
          <span className="flex h-4 items-end gap-0.5" aria-hidden="true">
            {[0, 1, 2, 3, 4].map((bar) => (
              <motion.span key={bar} className="w-1 rounded-full bg-current" animate={{ height: ["30%", "100%", "45%"] }} transition={{ duration: 0.9, repeat: Infinity, delay: bar * 0.12 }} />
            ))}
          </span>
          {t("c_listening")}
        </p>
      ) : voice.transcribing ? (
        <p role="status" className="px-3 text-sm text-muted">{t("c_transcribing")}</p>
      ) : voice.engine !== "none" ? (
        <p className={cn("px-3 text-[0.8125rem] leading-snug", dark ? "text-white/55" : "text-muted")}>{voice.engine === "browser" ? t("c_browserVoiceNote") : t("c_serverVoiceNote")}</p>
      ) : null}
    </div>
  )
}

/** Four-stage plain tracker: Received → With officer → Work done → You check. */
export function JourneyTracker({ reached, tone = "calm", compact = false }: { reached: number; tone?: "calm" | "action" | "good" | "alert"; compact?: boolean }) {
  const { t } = useTranslation()
  const fill = tone === "alert" ? "bg-critical" : tone === "good" ? "bg-forest" : "bg-ember"
  return (
    <ol className={cn("grid grid-cols-4", compact ? "gap-1.5" : "gap-2")} aria-label={t("c_whereIsIt")}>
      {JOURNEY_STAGES.map((stage, index) => {
        const done = index < reached
        const current = index === reached || (reached >= JOURNEY_STAGES.length && index === JOURNEY_STAGES.length - 1)
        return (
          <li key={stage} className="grid gap-1.5" aria-current={current && reached < JOURNEY_STAGES.length ? "step" : undefined}>
            <span className={cn("h-2 rounded-full", done ? fill : current ? "bg-plum/25" : "bg-mist-deep")} aria-hidden="true" />
            <span className={cn("leading-tight", compact ? "text-xs" : "text-sm", done ? "font-semibold text-ink" : "text-muted")}>
              {done ? <span className="sr-only">✓ </span> : null}
              {t(stage)}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export function PageHero({ eyebrow, title, lead, children, className }: { eyebrow?: string; title: string; lead?: string; children?: ReactNode; className?: string }) {
  return (
    <section className={cn("dawn-gradient grain overflow-hidden rounded-civic-xl border border-line px-5 py-8 sm:px-10 sm:py-12", className)}>
      {eyebrow ? <p className="type-eyebrow text-ember">{eyebrow}</p> : null}
      <h1 className="type-title mt-2 max-w-3xl text-plum">{title}</h1>
      {lead ? <p className="type-lead mt-3 max-w-2xl text-muted">{lead}</p> : null}
      {children}
    </section>
  )
}

export { LoadingLine } from "./loading"
