import "@copilotkit/react-core/v2/styles.css"
import { CopilotChat, CopilotKitProvider, useAgent, useCopilotKit, UseAgentUpdate } from "@copilotkit/react-core/v2"
import { useQuery } from "@tanstack/react-query"
import { useEffect, useMemo, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Button, Field, Notice, Surface } from "../../components/ui"
import { control } from "../../components/form"
import type { Capabilities, Policy, RtiFormState, RtiHandoff, RtiPacketResponse } from "../../domain"
import { ApiError, api, authHeaders } from "../../services/api"
import { rememberKey } from "../../services/keys"

function failure(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message || fallback : fallback
}

const FORM_FIELDS: Array<keyof RtiFormState> = [
  "subject",
  "place",
  "coordinates",
  "category",
  "public_authority",
  "background",
  "information_sought",
  "chronology",
  "department_tasks",
  "resolution_notes",
  "citizen_declaration",
  "application_text",
]

type AgentViewState = {
  case_packet?: Record<string, unknown>
  form?: Partial<RtiFormState>
  status?: string
  filed?: boolean
  portal_url?: string
  portal_label?: string
  government_reference?: string | null
}

function runtimeUrl() {
  return import.meta.env.VITE_COPILOT_RUNTIME_URL || "/api/copilotkit"
}

export function RtiAgentPanel({ caseId, canFile, portal, onDone }: { caseId: string; canFile: boolean; portal?: Capabilities["rti"]; onDone: () => Promise<void> }) {
  if (!portal?.available || !portal.agui?.available) return null
  return (
    <CopilotKitProvider runtimeUrl={runtimeUrl()} agentId={portal.agui.agent_id} useSingleEndpoint={false} headers={authHeaders} enableInspector={false} showDevConsole={false}>
      <RtiAgentBody caseId={caseId} canFile={canFile} portal={portal} onDone={onDone} />
    </CopilotKitProvider>
  )
}

function RtiAgentBody({ caseId, canFile, portal, onDone }: { caseId: string; canFile: boolean; portal: NonNullable<Capabilities["rti"]>; onDone: () => Promise<void> }) {
  const { t } = useTranslation()
  const { copilotkit } = useCopilotKit()
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const { agent, isReady } = useAgent({
    agentId: portal.agui?.agent_id ?? "rti_fill_agent",
    updates: [UseAgentUpdate.OnStateChanged, UseAgentUpdate.OnRunStatusChanged],
  })
  const [understood, setUnderstood] = useState(false)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [handoff, setHandoff] = useState<RtiHandoff | null>(null)
  const [fallbackForm, setFallbackForm] = useState<Partial<RtiFormState>>({})
  const autoStarted = useRef(false)
  const state = (agent.state ?? {}) as AgentViewState
  const form = useMemo(() => Object.keys(state.form ?? {}).length > 0 ? state.form ?? {} : fallbackForm, [fallbackForm, state.form])

  useEffect(() => {
    autoStarted.current = false
    setFallbackForm({})
  }, [caseId])

  useEffect(() => {
    if (!canFile || autoStarted.current) return
    autoStarted.current = true
    void prepareAndFill()
  }, [canFile, isReady, caseId])

  async function prepareAndFill() {
    setError("")
    setBusy(true)
    try {
      const packet = await api<RtiPacketResponse>(`/api/v1/cases/${caseId}/rti/packet`)
      const packetRecord = packet.packet as Record<string, unknown>
      const packetForm = FORM_FIELDS.reduce<Partial<RtiFormState>>((current, key) => {
        const value = packetRecord[key]
        return value == null ? current : { ...current, [key]: String(value) }
      }, {
        case_reference: packet.packet.case_reference ?? packet.packet.case_id,
        portal_url: packet.portal_url,
        portal_label: packet.portal_label,
        filed: false,
        government_reference: null,
      })
      setFallbackForm(packetForm)
      if (!isReady) return
      agent.setState({
        case_packet: packet.packet,
        form: packetForm,
        status: "loading",
        filed: false,
        government_reference: null,
        portal_url: packet.portal_url,
        portal_label: packet.portal_label,
      })
      agent.addMessage({
        id: crypto.randomUUID(),
        role: "user",
        content: "Fill every RTI form field from the case_packet in shared state. Do not claim the RTI was filed.",
      })
      await copilotkit.runAgent({ agent })
    } catch (caught) {
      setError(failure(caught, t("rtiAgentUnavailable")))
    } finally {
      setBusy(false)
    }
  }

  function updateField(key: keyof RtiFormState, value: string) {
    agent.setState({
      ...state,
      form: { ...form, [key]: value },
      filed: false,
      government_reference: null,
    })
  }

  async function openPortal() {
    setError("")
    setBusy(true)
    try {
      if (!policy.data?.version) throw new Error(t("unavailable"))
      await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose: "EXTERNAL_RTI_PORTAL_HANDOFF", granted: true, policy_version: policy.data.version }) })
      const key = rememberKey(sessionStorage, `rti:${caseId}`)
      const result = await api<RtiHandoff>(`/api/v1/cases/${caseId}/rti/handoff`, {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify({ confirm_open_portal: true, understand_not_filed: true }),
      })
      const text = String(form.application_text || result.application_text)
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" })
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = `nagarsuno-rti-${caseId}.txt`
      link.click()
      URL.revokeObjectURL(url)
      window.open(result.portal_url, "_blank", "noopener,noreferrer")
      setHandoff(result)
      if (isReady) agent.setState({ ...state, filed: false, government_reference: null, status: "portal_opened" })
      await onDone()
    } catch (caught) {
      setError(failure(caught, t("conflict")))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Surface className="grid gap-4 p-5 sm:p-6">
      <header className="grid gap-2">
        <h2 className="serif text-3xl">{t("rtiTitle")}</h2>
        <p>{t("rtiAgentLead", { portal: portal.portal_label })}</p>
        <p className="text-muted">{t("rtiHonest")}</p>
        <p className="text-muted">{t("rtiAgentMode")}</p>
      </header>
      {!canFile ? <p>{t("rtiNeedDispute")}</p> : null}
      {canFile && !isReady ? <p className="text-muted">{t("rtiAgentFallback")}</p> : null}
      {canFile ? (
        <div className="flex flex-wrap gap-2">
          <Button type="button" tone="quiet" disabled={busy} onClick={() => void prepareAndFill()}>{isReady ? t("rtiAgentFill") : t("rtiPacketFill")}</Button>
        </div>
      ) : null}
      {state.status === "filled" || Object.keys(form).length > 0 ? (
        <div className="grid gap-3">
          <p>{t("rtiAgentFilled")}</p>
          {FORM_FIELDS.map((key) => (
            <Field key={key} label={t(`rtiField_${key}`)}>
              {key === "application_text" || key === "information_sought" || key === "chronology" || key === "background" || key === "department_tasks" || key === "resolution_notes" || key === "citizen_declaration" ? (
                <textarea className={`${control} min-h-28 py-2`} value={String(form[key] ?? "")} onChange={(event) => updateField(key, event.target.value)} />
              ) : (
                <input className={control} value={String(form[key] ?? "")} onChange={(event) => updateField(key, event.target.value)} />
              )}
            </Field>
          ))}
          <label className="flex min-h-11 items-center gap-2">
            <input type="checkbox" checked={understood} onChange={(event) => setUnderstood(event.target.checked)} />
            {t("rtiUnderstand")}
          </label>
          <Button type="button" disabled={!understood || busy || !form.application_text || !policy.data} onClick={() => void openPortal()}>{t("rtiOpen")}</Button>
        </div>
      ) : null}
      {handoff ? (
        <div className="grid gap-2 border border-line bg-white p-3">
          <p>{t("rtiOpened", { portal: handoff.portal_label })}</p>
          <p>{t("rtiNotFiled")}</p>
          <p className="text-muted">{t("rtiNoReference")}</p>
        </div>
      ) : null}
      <div className="min-h-64 overflow-hidden rounded-none border border-line bg-white">
        <CopilotChat
          agentId={portal.agui?.agent_id ?? "rti_fill_agent"}
          labels={{
            sidebarLabel: t("rtiAgentChatTitle"),
            welcomeMessageText: t("rtiAgentChatInitial"),
          }}
        />
      </div>
      <Notice>{error}</Notice>
    </Surface>
  )
}
