import { useQuery } from "@tanstack/react-query"
import { useTranslation } from "react-i18next"
import { useAuth } from "../../auth"
import { codeLabel, textValue } from "../../components/form"
import { Surface } from "../../components/ui"
import type { AnalyticsCategories, AnalyticsDependencies, AnalyticsNeglect, AnalyticsOverview, AnalyticsRecurrence } from "../../domain"
import { api } from "../../services/api"

function CountList({ items, prefix }: { items: { value: string; count: number }[]; prefix?: string }) {
  const { t } = useTranslation()
  if (items.length === 0) return <p className="text-muted">{t("analyticsNone")}</p>
  return (
    <ul className="grid gap-2">
      {items.map((item) => {
        const label = prefix === "category" ? codeLabel(t, "category", item.value) : prefix === "status" ? textValue(t, item.value) : item.value
        return <li key={item.value} className="flex justify-between gap-3 rounded-2xl bg-[#f6f7f9] px-3 py-2"><span>{label}</span><strong>{item.count}</strong></li>
      })}
    </ul>
  )
}

export function AnalyticsPanel() {
  const { t } = useTranslation()
  const principal = useAuth((state) => state.principal)
  const key = [principal?.id, principal?.role]
  const overview = useQuery({ queryKey: ["analytics", "overview", ...key], queryFn: () => api<AnalyticsOverview>("/api/v1/analytics/overview") })
  const categories = useQuery({ queryKey: ["analytics", "categories", ...key], queryFn: () => api<AnalyticsCategories>("/api/v1/analytics/categories") })
  const dependencies = useQuery({ queryKey: ["analytics", "dependencies", ...key], queryFn: () => api<AnalyticsDependencies>("/api/v1/analytics/dependencies") })
  const recurrence = useQuery({ queryKey: ["analytics", "recurrence", ...key], queryFn: () => api<AnalyticsRecurrence>("/api/v1/analytics/recurrence") })
  const neglect = useQuery({ queryKey: ["analytics", "neglect", ...key], queryFn: () => api<AnalyticsNeglect>("/api/v1/analytics/neglect") })
  const counts = overview.data?.counts
  const limitations = overview.data?.limitations ?? categories.data?.limitations ?? dependencies.data?.limitations ?? recurrence.data?.limitations ?? neglect.data?.limitations ?? []
  const countRows = counts ? ([
    ["cases", counts.cases],
    ["tasks", counts.tasks],
    ["citizen_evidence", counts.citizen_evidence],
    ["work_evidence", counts.work_evidence],
    ["escalation_dossiers", counts.escalation_dossiers],
    ["confirmed_issue_links", counts.confirmed_issue_links],
  ] as const) : []
  const maxCount = Math.max(1, ...countRows.map(([, value]) => value))
  if (overview.isError) {
    return (
      <Surface className="grid gap-2 p-5 sm:p-6">
        <h2 className="serif text-3xl">{t("analyticsTitle")}</h2>
        <p role="alert" className="text-critical">{t("unavailable")}</p>
      </Surface>
    )
  }
  return (
    <Surface className="grid gap-5 p-5 sm:p-6">
      <header className="grid gap-2">
        <h2 className="serif text-3xl">{t("analyticsTitle")}</h2>
        <p className="text-muted">{t("analyticsLead")}</p>
        {overview.data ? <p>{t("analyticsScope")}: {codeLabel(t, "role", overview.data.scope.role)} · {codeLabel(t, "analytics_visibility", overview.data.scope.visibility)} · {t("analyticsCases")} {overview.data.scope.case_count}</p> : null}
      </header>
      {counts ? (
        <dl className="grid gap-3 sm:grid-cols-3">
          {countRows.map(([key, value]) => (
            <div key={key} className="rounded-[24px] bg-[#f6f7f9] px-4 py-4">
              <dt className="text-sm text-muted">{t(`analytics_count_${key}`)}</dt>
              <dd className="mt-1 text-3xl text-navy">{value}</dd>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-white">
                <div className="h-full rounded-full bg-teal" style={{ width: `${Math.max(6, Math.round((value / maxCount) * 100))}%` }} />
              </div>
            </div>
          ))}
        </dl>
      ) : <p>{t("loading")}</p>}
      <div className="grid gap-4 lg:grid-cols-[1.2fr_0.8fr]">
        <section className="grid gap-3 rounded-[26px] bg-[#101010] p-4 text-white">
          <div>
            <h3 className="serif text-2xl">{t("analyticsTaskStatus")}</h3>
            <p className="text-sm text-white/60">{t("analyticsDependencySummary", { edges: dependencies.data?.dependency_edges ?? 0, blocked: dependencies.data?.blocked_tasks ?? 0 })}</p>
          </div>
          <div className="grid gap-3">
            {(dependencies.data?.tasks_by_status ?? []).map((item) => (
              <div key={item.value} className="grid gap-1">
                <div className="flex justify-between gap-3 text-sm"><span>{textValue(t, item.value)}</span><strong>{item.count}</strong></div>
                <div className="h-2 overflow-hidden rounded-full bg-white/15">
                  <div className="progress-track h-full rounded-full" style={{ width: `${Math.max(8, Math.round((item.count / Math.max(1, dependencies.data?.tasks_by_status.reduce((total, row) => total + row.count, 0) ?? 1)) * 100))}%` }} />
                </div>
              </div>
            ))}
          </div>
        </section>
        <section className="grid gap-3 rounded-[26px] bg-[#f6f7f9] p-4">
          <h3 className="serif text-2xl">{t("analyticsScopeSnapshot")}</h3>
          {overview.data ? (
            <dl className="grid gap-2 text-sm">
              <div className="flex justify-between gap-3 rounded-2xl bg-white px-3 py-2"><dt>{t("role")}</dt><dd>{codeLabel(t, "role", overview.data.scope.role)}</dd></div>
              <div className="flex justify-between gap-3 rounded-2xl bg-white px-3 py-2"><dt>{t("analyticsRecordsVisible")}</dt><dd>{codeLabel(t, "analytics_visibility", overview.data.scope.visibility)}</dd></div>
              <div className="flex justify-between gap-3 rounded-2xl bg-white px-3 py-2"><dt>{t("analyticsCases")}</dt><dd>{overview.data.scope.case_count}</dd></div>
            </dl>
          ) : null}
          <p className="text-sm text-muted">{t("analyticsNoFilter")}</p>
          <p className="text-sm text-muted">{t("analyticsNoInference")}</p>
        </section>
        <section className="grid gap-2">
          <h3 className="serif text-2xl">{t("analyticsCategories")}</h3>
          <CountList items={categories.data?.categories ?? []} prefix="category" />
        </section>
        <section className="grid gap-2">
          <h3 className="serif text-2xl">{t("analyticsRecurrence")}</h3>
          <CountList items={recurrence.data?.confirmed_links ?? []} prefix="category" />
          {recurrence.data ? <p className="text-muted">{recurrence.data.inferred_recurrence ? t("yes") : t("analyticsNoInference")} · {recurrence.data.merged ? t("analyticsMerged") : t("analyticsNotMerged")}</p> : null}
        </section>
        <section className="grid gap-2">
          <h3 className="serif text-2xl">{t("analyticsNeglect")}</h3>
          {neglect.data ? (
            <dl className="grid gap-2">
              <div className="flex justify-between gap-3 rounded-2xl bg-[#f6f7f9] px-3 py-2"><dt>{t("analyticsOpenCases")}</dt><dd>{neglect.data.stored_indicators.open_cases}</dd></div>
              <div className="flex justify-between gap-3 rounded-2xl bg-[#f6f7f9] px-3 py-2"><dt>{t("analyticsUnassignedTasks")}</dt><dd>{neglect.data.stored_indicators.unassigned_tasks}</dd></div>
              <div className="flex justify-between gap-3 rounded-2xl bg-[#f6f7f9] px-3 py-2"><dt>{t("analyticsAwaitingCitizen")}</dt><dd>{neglect.data.stored_indicators.awaiting_citizen_verification}</dd></div>
            </dl>
          ) : null}
          {neglect.data ? <p className="text-muted">{neglect.data.score_available ? t("analyticsScoreAvailable") : t("analyticsNoScore")}</p> : null}
        </section>
      </div>
      {limitations.length > 0 ? (
        <section className="grid gap-2">
          <h3 className="serif text-2xl">{t("limitations")}</h3>
          <ul className="grid gap-1 text-muted">{limitations.map((item) => <li key={item}>{item}</li>)}</ul>
        </section>
      ) : null}
    </Surface>
  )
}
