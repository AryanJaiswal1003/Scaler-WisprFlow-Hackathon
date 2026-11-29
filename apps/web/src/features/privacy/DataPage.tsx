import { useQueries, useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { useTranslation } from "react-i18next"
import { useAuth } from "../../auth"
import { codeLabel } from "../../components/form"
import { Button, PrivateImage, StatusLine } from "../../components/ui"
import type { Assessment, DataExportIndex, DataExportPage } from "../../domain"
import { AssessmentView } from "../report/ReportPage"
import { api } from "../../services/api"

const codedValue: Record<string, Record<string, string>> = {
  consents: { purpose: "purpose" },
  memories: { key: "memory" },
  drafts: { category: "category", location_source: "location" },
  conversations: { language: "language" },
  voice_sessions: { status: "status" },
  cases: { status: "status", lifecycle_status: "status", administrative_outcome: "status", citizen_verification: "status" },
  tasks: { status: "status" },
  case_events: { kind: "event" },
  resolution_assessments: { outcome: "status" },
  feedback: { decision: "status" },
  jobs: { status: "status" },
}

const namedField: Record<string, string> = {
  id: "reference",
  description: "description",
  location: "location",
  category: "category",
  purpose: "purpose",
  version: "version",
  created_at: "created",
  agency: "agency",
  action: "action",
  width: "width",
  height: "height",
  sha256: "sha",
  status: "filterStatus",
  role: "role",
  language: "language",
  latitude: "latitude",
  longitude: "longitude",
  location_source: "locationSource",
  location_uncertainty_m: "uncertainty",
  altitude_m: "altitude",
  heading_degrees: "heading",
  heading_reference: "heading",
  horizontal_accuracy_m: "horizontalAccuracy",
  captured_at: "capturedAt",
  camera_make: "cameraMake",
  camera_model: "cameraModel",
  public_issue: "publicIssue",
  granted: "granted",
  policy_version: "policyVersion",
  provider: "provider",
  task_id: "field_subject_id",
  lifecycle_status: "caseStatus",
  administrative_outcome: "officialResponse",
  citizen_verification: "verificationState",
  limitations: "limitations",
  candidates: "candidates",
  dependencies: "dependencies",
  tasks: "source_task_ids",
  reason: "providerReason",
  source: "rulesSource",
}

const sourceListField = new Set(["issue_ids", "event_ids", "task_ids", "assessment_ids", "response_ids", "citizen_evidence_ids", "task_evidence_ids"])

const namedIdentifier = new Set(["response_id", "response_ids", "assessment_id", "assessment_ids", "subject_id", "task_id", "task_ids", "case_id", "evidence_id", "evidence_ids", "citizen_evidence_ids", "task_evidence_ids", "event_ids", "issue_ids"])

function fieldName(t: (key: string, options?: { defaultValue?: string }) => string, name: string) {
  if (sourceListField.has(name)) return codeLabel(t, "source", name)
  const known = namedField[name]
  return known ? t(known) : codeLabel(t, "field", name)
}

const sharedPrefix: Record<string, string> = {
  purpose: "purpose",
  category: "category",
  location_source: "location",
  heading_reference: "heading",
  language: "language",
  kind: "event",
  status: "status",
  lifecycle_status: "status",
  administrative_outcome: "status",
  citizen_verification: "status",
  outcome: "status",
  decision: "status",
}

function valuePrefix(section: string, name: string) {
  if (section === "memories" && name === "key") return "memory"
  return codedValue[section]?.[name] ?? sharedPrefix[name]
}

function ExportValue({ section, name, value, names, dossierIds }: { section: string; name: string; value: unknown; names?: Record<string, string>; dossierIds?: Set<string> }) {
  const { t } = useTranslation()
  if ((section === "evidence" || section === "task_evidence") && name === "content_url" && typeof value === "string") {
    const named = names ? Object.entries(names).filter(([id]) => id.length > 0 && value.includes(id)) : []
    const fallback = section === "task_evidence" ? t("source_task_evidence_ids") : t("citizenPhotograph")
    return <PrivateImage path={value} alt={named.length === 1 ? named[0][1] : fallback} />
  }
  if (section === "evidence_assessments" && name === "result" && value && typeof value === "object" && !Array.isArray(value)) return <AssessmentView assessment={value as Assessment} />
  if (namedIdentifier.has(name) && typeof value === "string" && names?.[value]) return <><span className="block">{names[value]}</span><span className="text-muted">{value}</span></>
  if (section === "case_events" && name === "detail" && typeof value === "string" && names) {
    const matches = Object.entries(names).filter(([id]) => id.length > 0 && value.includes(id))
    if (matches.length === 1 && dossierIds?.has(matches[0][0])) return <>{t("sentFalse")}</>
    if (matches.length === 1) return <><span className="block">{matches[0][1]}</span><span className="text-muted">{matches[0][0]}</span></>
  }
  if (value == null || value === "") return <>—</>
  if (typeof value === "boolean") return <>{value ? t("yes") : t("no")}</>
  if (Array.isArray(value)) {
    if (value.length === 0) return <>—</>
    return (
      <ul className="grid gap-2">
        {value.map((item, index) => (
          <li key={index}>{item && typeof item === "object" ? <ExportFields section={section} record={item as Record<string, unknown>} names={names} /> : <ExportValue section={section} name={name} value={item} names={names} />}</li>
        ))}
      </ul>
    )
  }
  if (typeof value === "object") return <ExportFields section={section} record={value as Record<string, unknown>} names={names} />
  const text = String(value)
  const prefix = typeof value === "string" ? valuePrefix(section, name) : undefined
  if (prefix === "status" && typeof value === "string") return <StatusLine code={value} />
  if (prefix && typeof value === "string") return <>{codeLabel(t, prefix, value)}</>
  return <>{text}</>
}

function relatedSections(visible: string) {
  if (visible === "resolution_assessments") return ["official_responses", "cases"]
  if (visible === "feedback") return ["resolution_assessments", "cases"]
  if (visible === "case_events") return ["tasks", "cases", "escalations", "task_evidence"]
  if (visible === "escalations") return ["cases", "tasks", "official_responses", "resolution_assessments", "case_events", "evidence", "drafts", "task_evidence"]
  if (visible === "task_evidence") return ["tasks"]
  if (visible === "tasks" || visible === "official_responses" || visible === "notifications") return ["cases"]
  if (visible === "evidence_assessments") return ["evidence", "drafts"]
  return []
}

function recordName(section: string, item: Record<string, unknown>, t: (key: string) => string, drafts: Map<string, string>) {
  if (typeof item.id !== "string") return null
  if (section === "official_responses" && typeof item.text === "string") return [item.id, item.text] as const
  if (section === "resolution_assessments" && typeof item.version === "number") return [item.id, `${t("version")} ${item.version}`] as const
  if (section === "tasks" && typeof item.action === "string") return [item.id, item.action] as const
  if (section === "cases" && typeof item.description === "string") return [item.id, item.description] as const
  if (section === "evidence") {
    const description = typeof item.draft_id === "string" ? drafts.get(item.draft_id) : undefined
    const size = typeof item.width === "number" && typeof item.height === "number" ? `${t("width")} ${item.width} · ${t("height")} ${item.height}` : ""
    const name = [description, size].filter(Boolean).join(" · ")
    if (name) return [item.id, name] as const
  }
  return null
}

function citedNames(base: Record<string, string>, cases: Record<string, unknown>[], events: Record<string, unknown>[], escalations: Record<string, unknown>[], taskEvidence: Record<string, unknown>[], t: (key: string, options?: { defaultValue?: string }) => string) {
  const names = { ...base }
  for (const item of cases) {
    const issue = item.issue
    if (!issue || typeof issue !== "object" || Array.isArray(issue)) continue
    const record = issue as Record<string, unknown>
    if (typeof record.id !== "string") continue
    const category = typeof record.category === "string" ? codeLabel(t, "category", record.category) : ""
    const location = typeof record.location === "string" ? record.location : ""
    const label = [category, location].filter(Boolean).join(" · ")
    if (label) names[record.id] = label
  }
  for (const event of events) {
    if (typeof event.id !== "string" || typeof event.kind !== "string") continue
    const kind = codeLabel(t, "event", event.kind)
    const task = typeof event.subject_id === "string" ? names[event.subject_id] ?? "" : ""
    names[event.id] = task ? `${kind} — ${task}` : kind
  }
  for (const dossier of escalations) {
    if (typeof dossier.id !== "string") continue
    const complaint = typeof dossier.case_id === "string" ? names[dossier.case_id] ?? "" : ""
    names[dossier.id] = complaint || dossier.id
  }
  for (const photo of taskEvidence) {
    if (typeof photo.id !== "string") continue
    const task = typeof photo.task_id === "string" ? names[photo.task_id] ?? "" : ""
    const description = typeof photo.description === "string" ? photo.description : ""
    const size = typeof photo.width === "number" && typeof photo.height === "number" ? `${t("width")} ${photo.width} · ${t("height")} ${photo.height}` : ""
    const label = [task, description, size].filter(Boolean).join(" · ")
    if (label) names[photo.id] = label
  }
  return names
}

async function allPages(section: string) {
  const items: Record<string, unknown>[] = []
  let cursor: string | null = null
  const seen = new Set<string>()
  for (;;) {
    const query = new URLSearchParams({ limit: "20" })
    if (cursor) query.set("cursor", cursor)
    const page = await api<DataExportPage>(`/api/v1/users/me/data-export/${section}?${query}`)
    items.push(...page.items)
    if (!page.next_cursor || seen.has(page.next_cursor)) return items
    seen.add(page.next_cursor)
    cursor = page.next_cursor
  }
}

function ExportFields({ section, record, names }: { section: string; record: Record<string, unknown>; names?: Record<string, string> }) {
  const { t } = useTranslation()
  const entries = Object.entries(record)
  if (entries.length === 0) return <>—</>
  return (
    <dl className="grid gap-1">
      {entries.map(([child, childValue]) => (
        <div key={child}>
          <dt className="text-muted">{fieldName(t, child)}</dt>
          <dd><ExportValue section={section} name={child} value={childValue} names={names} /></dd>
        </div>
      ))}
    </dl>
  )
}

export function DataPage() {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const index = useQuery({ queryKey: ["data-export", id], queryFn: () => api<DataExportIndex>("/api/v1/users/me/data-export") })
  const [section, setSection] = useState("")
  const [pages, setPages] = useState<DataExportPage[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const chosen = section || index.data?.sections[0] || ""
  const visible = pages[0]?.section ?? ""
  const related = relatedSections(visible)
  const relatedRows = useQueries({
    queries: related.map((sectionName) => ({
      queryKey: ["data-export-related", id, sectionName],
      queryFn: () => allPages(sectionName),
    })),
  })
  const bySection = new Map(related.map((sectionName, index) => [sectionName, relatedRows[index]?.data ?? []]))
  const drafts = new Map((bySection.get("drafts") ?? []).flatMap((item) => typeof item.id === "string" && typeof item.description === "string" ? [[item.id, item.description] as const] : []))
  const items = pages.flatMap((page) => page.items)
  const dossierIds = new Set((bySection.get("escalations") ?? []).flatMap((item) => typeof item.id === "string" ? [item.id] : []))
  const taskEvidence = [...(bySection.get("task_evidence") ?? []), ...(visible === "task_evidence" ? items : [])]
  const responseNames = citedNames(Object.fromEntries(related.flatMap((sectionName) => (bySection.get(sectionName) ?? []).flatMap((item) => {
    const named = recordName(sectionName, item, t, drafts)
    return named ? [named] : []
  }))), bySection.get("cases") ?? [], bySection.get("case_events") ?? [], bySection.get("escalations") ?? [], taskEvidence, t)
  const cursor = pages.at(-1)?.next_cursor ?? null

  async function load(nextSection: string, nextCursor: string | null) {
    setError("")
    setLoading(true)
    try {
      const query = new URLSearchParams({ limit: "20" })
      if (nextCursor) query.set("cursor", nextCursor)
      const page = await api<DataExportPage>(`/api/v1/users/me/data-export/${nextSection}?${query}`)
      setPages((current) => nextCursor ? [...current, page] : [page])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("unavailable"))
    } finally {
      setLoading(false)
    }
  }

  function choose(nextSection: string) {
    setSection(nextSection)
    setPages([])
    void load(nextSection, null)
  }

  const account = index.data?.account
  return (
    <div className="grid max-w-3xl gap-6">
      <h1 className="serif text-4xl text-navy">{t("yourData")}</h1>
      <p>{t("dataIntro")}</p>
      {index.isError ? <p>{t("unavailable")}</p> : null}
      {account ? <p>{account.email} · {codeLabel(t, "role", account.role)}</p> : null}
      <ul className="grid gap-2">{(index.data?.limitations ?? []).map((item) => <li key={item}>{item}</li>)}</ul>
      <div className="flex flex-wrap gap-2">
        {(index.data?.sections ?? []).map((item) => (
          <Button key={item} type="button" tone={item === chosen && pages.length > 0 ? undefined : "quiet"} onClick={() => choose(item)}>{codeLabel(t, "section", item)}</Button>
        ))}
      </div>
      {pages.length > 0 ? (
        <section className="grid gap-3">
          <h2 className="serif text-2xl">{codeLabel(t, "section", pages[0].section)}</h2>
          {items.length === 0 ? <p>{t("sectionEmpty")}</p> : null}
          {items.map((item) => (
            <dl key={String(item.id)} className="grid gap-2 rounded-3xl bg-white px-5 py-4 shadow-[0_8px_30px_rgba(17,24,39,0.06)]">
              {Object.entries(item).map(([name, value]) => (
                <div key={name}>
                  <dt className="text-muted">{fieldName(t, name)}</dt>
                  <dd><ExportValue section={pages[0].section} name={name} value={value} names={related.length > 0 ? responseNames : undefined} dossierIds={dossierIds} /></dd>
                </div>
              ))}
            </dl>
          ))}
          {cursor ? <Button type="button" tone="quiet" disabled={loading} onClick={() => void load(pages[0].section, cursor)}>{t("nextPage")}</Button> : null}
        </section>
      ) : null}
      {error ? <p role="alert">{error}</p> : null}
    </div>
  )
}
