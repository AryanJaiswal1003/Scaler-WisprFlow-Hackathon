import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useTranslation } from "react-i18next"
import { useAuth } from "../../auth"
import { codeLabel, control } from "../../components/form"
import { Button, EmptyState, Field, Notice, Surface } from "../../components/ui"
import type { Capabilities, Consent, Memory, Policy, Preferences } from "../../domain"
import { api } from "../../services/api"
import { signOut } from "../../services/session"

function groupedConsents(records: Consent[]) {
  const groups = new Map<string, { record: Consent; count: number; latest: string }>()
  for (const record of records) {
    const key = [record.purpose, String(record.granted), record.policy_version].join("\u0000")
    const current = groups.get(key)
    if (!current) {
      groups.set(key, { record, count: 1, latest: record.created_at })
      continue
    }
    current.count += 1
    if (record.created_at > current.latest) current.latest = record.created_at
  }
  return [...groups.values()].sort((left, right) => right.latest.localeCompare(left.latest))
}

export function PrivacyPage() {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const setPrincipal = useAuth((state) => state.setPrincipal)
  const queryClient = useQueryClient()
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const consents = useQuery({ queryKey: ["consents", id], queryFn: () => api<Consent[]>("/api/v1/users/me/consents") })
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const preferences = useQuery({ queryKey: ["preferences", id], queryFn: () => api<Preferences>("/api/v1/users/me/preferences") })
  const [message, setMessage] = useState("")
  const [language, setLanguage] = useState("")
  const [communication, setCommunication] = useState("")
  const [slow, setSlow] = useState<boolean | null>(null)
  const [consentChoicesOpen, setConsentChoicesOpen] = useState(false)
  const [closing, setClosing] = useState(false)
  const currentLanguage = language || preferences.data?.language || "en"
  const currentCommunication = communication || preferences.data?.communication || "text"
  const slowValue = slow ?? preferences.data?.slow_speech ?? false
  const consentHistory = groupedConsents(consents.data ?? [])
  async function record(purpose: string, granted: boolean) {
    if (!policy.data) return
    await api("/api/v1/users/me/consents", { method: "POST", body: JSON.stringify({ purpose, granted, policy_version: policy.data.version }) })
    setMessage(t("consentRecorded"))
    await queryClient.invalidateQueries({ queryKey: ["consents", id] })
  }
  async function savePreferences() {
    await api("/api/v1/users/me/preferences", { method: "PUT", body: JSON.stringify({ language: currentLanguage, communication: currentCommunication, slow_speech: slowValue }) })
    setMessage(t("preferencesSaved"))
  }
  return (
    <div className="mx-auto grid w-full max-w-3xl gap-6">
      <header className="grid gap-2">
        <h1 className="serif text-4xl text-navy">{t("privacy")}</h1>
        <p className="text-muted">{t("translationsNote")}</p>
      </header>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-2xl">{t("privacyBodies")}</h2>
        <p>{policy.data?.conversation_storage}</p>
        <p>{policy.data?.optional_personal_memory}</p>
        <p>{policy.data?.data_access}</p>
        <p>{policy.data?.external_processing}</p>
        <p>{policy.data?.evidence}</p>
        <p className="text-muted">{t("policyVersion")} {policy.data?.version}</p>
      </Surface>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-2xl">{t("consentHistory")}</h2>
        <details className="rounded-2xl border border-line bg-elevated px-4 py-3" open={consentChoicesOpen} onToggle={(event) => setConsentChoicesOpen(event.currentTarget.open)}>
          <summary className="cursor-pointer font-semibold text-navy">{t("consentChoices")} ({policy.data?.purposes.length ?? 0})</summary>
          {consentChoicesOpen ? <div className="mt-3 grid gap-2">
            {(policy.data?.purposes ?? []).map((purpose) => (
              <div key={purpose} className="flex flex-wrap items-center justify-between gap-3 border-b border-line py-3 last:border-b-0">
                <p>{codeLabel(t, "purpose", purpose)}</p>
                <span className="flex gap-2">
                  <Button type="button" onClick={() => void record(purpose, true)}>{t("grant")}</Button>
                  <Button type="button" tone="quiet" onClick={() => void record(purpose, false)}>{t("withdraw")}</Button>
                </span>
              </div>
            ))}
          </div> : null}
        </details>
        <ul className="grid gap-2">{consentHistory.map(({ record: recordItem, count, latest }) => <li key={`${recordItem.purpose}:${recordItem.granted}:${recordItem.policy_version}`} className="rounded-2xl bg-elevated px-4 py-3">{codeLabel(t, "purpose", recordItem.purpose)}: {recordItem.granted ? t("granted") : t("withdrawn")} · {recordItem.policy_version} · {new Date(latest).toLocaleString()} {count > 1 ? t("recordCount", { count }) : null}</li>)}</ul>
      </Surface>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-2xl">{t("savePreferences")}</h2>
        <p className="text-muted">{t("intakeEnglish")}</p>
        <Field label={t("preferenceLanguage")}>
          <select className={control} value={currentLanguage} onChange={(event) => setLanguage(event.target.value)}>
            {(capabilities.data?.intake.preference_languages ?? []).map((item) => <option key={item} value={item}>{codeLabel(t, "language", item)}</option>)}
          </select>
        </Field>
        <Field label={t("communication")}>
          <select className={control} value={currentCommunication} onChange={(event) => setCommunication(event.target.value)}>
            {(capabilities.data?.intake.communication ?? []).map((item) => <option key={item} value={item}>{codeLabel(t, "communication", item)}</option>)}
          </select>
        </Field>
        <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={slowValue} onChange={(event) => setSlow(event.target.checked)} />{t("slowSpeech")}</label>
        <Button type="button" onClick={() => void savePreferences()}>{t("savePreferences")}</Button>
      </Surface>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <h2 className="serif text-2xl">{t("closeAccount")}</h2>
        <p className="text-muted">{t("closeAccountLead")}</p>
        <Button type="button" tone="quiet" disabled={closing} onClick={() => {
          setClosing(true)
          void api<{ account_closed: boolean; backups_erased: boolean; retained: { submitted_complaints?: boolean } }>("/api/v1/users/me", { method: "DELETE" })
            .then((result) => {
              const notes = [t("accountClosed")]
              if (result.retained?.submitted_complaints) notes.push(t("accountKeptComplaints"))
              if (!result.backups_erased) notes.push(t("accountBackupsRemain"))
              setMessage(notes.join(" "))
              return signOut(queryClient, setPrincipal)()
            })
            .then(() => { window.location.assign("/") })
            .catch((caught) => {
              setClosing(false)
              setMessage(caught instanceof Error ? caught.message : t("unavailable"))
            })
        }}>{t("confirmCloseAccount")}</Button>
      </Surface>
      <Notice>{message}</Notice>
    </div>
  )
}

export function MemoryPage() {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const queryClient = useQueryClient()
  const policy = useQuery({ queryKey: ["policy"], queryFn: () => api<Policy>("/api/v1/privacy/policy") })
  const records = useQuery({ queryKey: ["memory", id], queryFn: () => api<Memory[]>("/api/v1/memory/records"), retry: false })
  const [keyName, setKeyName] = useState("")
  const [value, setValue] = useState("")
  const [error, setError] = useState("")
  async function save() {
    setError("")
    try {
      await api("/api/v1/memory/records", { method: "POST", body: JSON.stringify({ key: keyName, value }) })
      setValue("")
      await queryClient.invalidateQueries({ queryKey: ["memory", id] })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("unavailable"))
    }
  }
  return (
    <div className="mx-auto grid w-full max-w-3xl gap-6">
      <header className="grid gap-2">
        <h1 className="serif text-4xl text-navy">{t("memory")}</h1>
        <p className="text-muted">{t("memoryLead")}</p>
        <p className="text-muted">{t("optionalSeparate")}</p>
      </header>
      <Surface className="grid gap-3 p-5 sm:p-6">
        <Field label={t("purpose")}>
          <select className={control} value={keyName} onChange={(event) => setKeyName(event.target.value)}>
            <option value="" />
            {(policy.data?.memory_keys ?? []).map((item) => <option key={item} value={item}>{codeLabel(t, "memory", item)}</option>)}
          </select>
        </Field>
        <Field label={t("memoryValue")}><textarea className={`${control} min-h-24 py-2`} value={value} onChange={(event) => setValue(event.target.value)} /></Field>
        <div className="flex flex-wrap gap-2">
          <Button type="button" disabled={!keyName || !value.trim()} onClick={() => void save()}>{t("saveMemory")}</Button>
          <Button type="button" tone="quiet" onClick={() => void api("/api/v1/memory/optional", { method: "DELETE" }).then(() => queryClient.invalidateQueries({ queryKey: ["memory", id] }))}>{t("deleteOptional")}</Button>
        </div>
      </Surface>
      {records.data && records.data.length > 0 ? (
        <ul className="grid gap-3">
          {records.data.map((record) => (
            <li key={record.id}>
              <Surface className="flex flex-wrap items-center justify-between gap-3 p-5">
                <span>{codeLabel(t, "memory", record.key)}: {record.value}</span>
                <button type="button" className="min-h-11 underline" onClick={() => void api(`/api/v1/memory/records/${record.id}`, { method: "DELETE" }).then(() => queryClient.invalidateQueries({ queryKey: ["memory", id] }))}>{t("deleteMemory")}</button>
              </Surface>
            </li>
          ))}
        </ul>
      ) : null}
      {records.isError ? <p>{t("memoryLead")}</p> : null}
      {records.data?.length === 0 ? <EmptyState title={t("memory")} message={t("noMemory")} /> : null}
      <Notice>{error}</Notice>
    </div>
  )
}
