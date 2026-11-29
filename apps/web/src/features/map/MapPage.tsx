import { useQueries, useQuery } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router-dom"
import { useAuth } from "../../auth"
import { codeLabel, textValue } from "../../components/form"
import { DecisionLine, DimensionList, EmptyState, ResponsibilityList, StatusLine, Surface } from "../../components/ui"
import type { Capabilities, CaseDetail, CaseSummary, CitizenDecision, PublicIssueCollection } from "../../domain"
import { api } from "../../services/api"

async function publicIssues(): Promise<PublicIssueCollection> {
  const features: PublicIssueCollection["features"] = []
  let limitations: string[] = []
  let cursor: string | null = null
  for (let page = 0; page < 20; page += 1) {
    const path: string = cursor ? `/api/v1/issues/geojson?limit=100&cursor=${encodeURIComponent(cursor)}` : "/api/v1/issues/geojson?limit=100"
    const body: PublicIssueCollection = await api<PublicIssueCollection>(path)
    features.push(...body.features)
    limitations = body.limitations
    if (!body.next_cursor) return { type: "FeatureCollection", features, next_cursor: null, limitations }
    cursor = body.next_cursor
  }
  return { type: "FeatureCollection", features, next_cursor: cursor, limitations }
}

export function MapPage() {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const cases = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseSummary[]>("/api/v1/cases") })
  const published = useQuery({ queryKey: ["public-issues"], enabled: capabilities.data?.maps.public_geojson === true, queryFn: publicIssues })
  const details = useQueries({
    queries: (cases.data ?? []).map((item) => ({
      queryKey: ["case", item.id],
      queryFn: () => api<CaseDetail>(`/api/v1/cases/${item.id}`),
    })),
  })
  const byCase = new Map(details.flatMap((result) => result.data ? [[result.data.id, result.data] as const] : []))
  const caseIds = (cases.data ?? []).map((item) => item.id)
  const decisions = useQueries({
    queries: caseIds.map((caseId) => ({
      queryKey: ["feedback", caseId],
      queryFn: () => api<CitizenDecision[]>(`/api/v1/cases/${caseId}/feedback`),
    })),
  })
  const decisionText = (caseId: string) => {
    const decision = decisions[caseIds.indexOf(caseId)]?.data?.at(-1)
    return decision ? `${t("recordedDecisions")}: ${t("version")} ${decision.assessment_version} · ${textValue(t, decision.decision)} — ${decision.comment}` : ""
  }
  const points = (cases.data ?? []).flatMap((item) => {
    if (item.latitude == null || item.longitude == null) return []
    const detail = byCase.get(item.id)
    const open = (detail?.tasks ?? []).filter((task) => task.status && task.status !== "COMPLETED" && task.status !== "CANCELLED")
    return [{
      id: item.id,
      latitude: item.latitude,
      longitude: item.longitude,
      label: item.description,
      status: textValue(t, item.status),
      physical: detail?.dimensions ? `${t("physicalResolution")}: ${detail.dimensions.physical_resolution_established ? t("yes") : t("no")}` : "",
      cited: typeof detail?.dimensions?.latest_check_cited === "boolean" ? `${t("latestCheckCited")}: ${detail.dimensions.latest_check_cited ? t("yes") : t("no")}` : "",
      openWork: detail ? open.length === 0 ? `${t("unresolvedTasks")}: ${t("no")}` : open.map((task) => [task.action, task.agency].filter(Boolean).join(" · ")).join("\n") : "",
      decision: decisionText(item.id),
      href: `/app/complaints/${item.id}`,
      color: "#087F78",
    }]
  })
  const publicPoints = (published.data?.features ?? []).flatMap((feature) => {
    const [longitude, latitude] = feature.geometry.coordinates
    if (latitude == null || longitude == null) return []
    return [{
      id: `public:${feature.id}`,
      latitude,
      longitude,
      label: codeLabel(t, "category", feature.properties.category),
      status: t("coarsePublic"),
      physical: `${t("uncertainty")}: ${feature.properties.location_uncertainty_m}`,
      cited: "",
      openWork: "",
      decision: "",
      color: "#1F4B99",
    }]
  })
  const plottedPoints = [...points, ...publicPoints]
  const mappedCases = points.length
  const totalCases = cases.data?.length ?? 0
  const openWork = details.reduce((count, result) => count + ((result.data?.tasks ?? []).filter((task) => task.status && task.status !== "COMPLETED" && task.status !== "CANCELLED").length), 0)
  const waiting = (cases.data ?? []).filter((item) => item.status === "AWAITING_CITIZEN_VERIFICATION").length
  const center = capabilities.data?.maps.default_center
  const mapStyleUrl = capabilities.data?.maps.style_url
  const loadFailed = capabilities.isError || cases.isError || published.isError || details.some((detail) => detail.isError)
  const [listOpen, setListOpen] = useState(false)
  return (
    <div className="grid gap-6">
      {loadFailed ? <Surface className="p-5"><p role="alert" className="text-critical">{t("unavailable")}</p></Surface> : null}
      <section className="relative overflow-hidden rounded-civic-xl border border-line bg-soft-accent p-3 shadow-civic-lg sm:p-5">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_78%_12%,rgba(255,255,255,0.82),transparent_32%),linear-gradient(135deg,rgba(255,255,255,0.65),rgba(247,248,245,0.2))]" aria-hidden="true" />
        <div className="relative grid gap-4 rounded-civic-xl bg-white/72 p-3 shadow-[inset_0_0_0_1px_rgba(255,255,255,0.85)] backdrop-blur-xl lg:min-h-[720px] lg:grid-cols-[280px_1fr] lg:p-5">
          <aside className="order-2 z-10 grid content-start gap-4 rounded-civic-lg border border-line bg-white/90 p-4 shadow-civic-md lg:order-1">
            <div>
              <p className="text-sm text-muted">{t("citySignals")}</p>
              <h1 className="serif text-4xl text-navy">{t("bangaloreMapTitle")}</h1>
              <p className="mt-2 text-sm text-muted">{t("bangaloreMapLead")}</p>
            </div>
            <dl className="grid grid-cols-2 gap-2">
              <div className="rounded-2xl bg-elevated px-3 py-3">
                <dt className="text-xs text-muted">{t("reportsOnMap")}</dt>
                <dd className="text-3xl text-navy">{mappedCases}</dd>
              </div>
              <div className="rounded-2xl bg-elevated px-3 py-3">
                <dt className="text-xs text-muted">{t("activeReports")}</dt>
                <dd className="text-3xl text-navy">{totalCases}</dd>
              </div>
              <div className="rounded-2xl bg-elevated px-3 py-3">
                <dt className="text-xs text-muted">{t("unresolvedTasks")}</dt>
                <dd className="text-3xl text-navy">{openWork}</dd>
              </div>
              <div className="rounded-2xl bg-elevated px-3 py-3">
                <dt className="text-xs text-muted">{t("awaitingVerification")}</dt>
                <dd className="text-3xl text-navy">{waiting}</dd>
              </div>
            </dl>
            <div className="grid gap-2">
              <p className="text-sm text-muted">{t("mapLayers")}</p>
              <p className="flex items-center justify-between rounded-2xl bg-navy px-3 py-2 text-sm text-white"><span>{t("mapOwnedLayer")}</span><span>{points.length}</span></p>
              <p className="flex items-center justify-between rounded-2xl bg-[#eef3ff] px-3 py-2 text-sm text-[#1F4B99]"><span>{t("mapPublicLayer")}</span><span>{publicPoints.length}</span></p>
              {center ? <p className="break-all text-xs text-muted">{t("mapDefaultCenter")}: {center.latitude}, {center.longitude}</p> : null}
            </div>
          </aside>
          <div className="order-1 relative min-w-0 overflow-hidden rounded-civic-lg bg-[#ece9df] shadow-civic-md lg:order-2">
            {center || plottedPoints.length > 0 ? mapStyleUrl ? <CivicMap points={plottedPoints} center={center} styleUrl={mapStyleUrl} /> : <p className="p-5">{capabilities.isLoading ? t("loading") : t("mapFailed")}</p> : <EmptyState title={t("map")} message={t("emptyMap")} />}
            <div className="pointer-events-none absolute left-3 top-3 z-10 grid max-w-[calc(100%-1.5rem)] gap-2 sm:left-4 sm:top-4 sm:max-w-xs">
              <div className="rounded-2xl bg-white/90 px-4 py-3 shadow-civic-md backdrop-blur">
                <p className="text-sm text-muted">{t("yourLocations")}</p>
                <p className="text-2xl text-navy">{mappedCases}/{totalCases}</p>
              </div>
              {capabilities.data?.maps.public_geojson === true ? (published.data?.limitations ?? []).slice(0, 2).map((line) => <p key={line} className="rounded-2xl bg-white/90 px-4 py-2 text-xs text-muted shadow-civic-sm backdrop-blur">{line}</p>) : <p className="rounded-2xl bg-white/90 px-4 py-2 text-xs text-muted shadow-civic-sm backdrop-blur">{t("publicMapUnavailable")}</p>}
            </div>
            <div className="pointer-events-none absolute bottom-3 left-3 right-3 z-10 grid gap-3 md:grid-cols-[1.2fr_0.8fr]">
              <div className="rounded-civic-lg bg-navy/88 px-5 py-4 text-white shadow-civic-md backdrop-blur">
                <p className="text-sm text-white/65">{t("mappedReports")}</p>
                <p className="mt-2 text-3xl">{mappedCases}</p>
                <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/20"><div className="h-full rounded-full bg-soft-accent" style={{ width: `${totalCases === 0 ? 0 : Math.round((mappedCases / totalCases) * 100)}%` }} /></div>
              </div>
              <div className="rounded-civic-lg bg-white/90 px-5 py-4 shadow-civic-md backdrop-blur">
                <p className="text-sm text-muted">{t("publicReports")}</p>
                <p className="mt-2 text-3xl text-navy">{publicPoints.length}</p>
                <p className="mt-1 text-xs text-muted">{t("coarsePublic")}</p>
              </div>
            </div>
          </div>
        </div>
      </section>
      <Surface className="grid gap-4 p-5 sm:p-6">
        <h2 className="serif text-3xl text-navy">{t("mapListTitle")}</h2>
        <details open={listOpen} onToggle={(event) => setListOpen(event.currentTarget.open)}>
          <summary className="cursor-pointer text-lg font-semibold text-navy">{t("showSection")} ({cases.data?.length ?? 0})</summary>
          {listOpen ? <ul className="mt-4 grid gap-4">
            {(cases.data ?? []).map((item) => (
              <li key={item.id} className="rounded-2xl bg-elevated p-4">
                <Link className="serif text-xl" to={`/app/complaints/${item.id}`}>{item.description}</Link>
                <p>{[item.category ? codeLabel(t, "category", item.category) : "", item.location].filter(Boolean).join(" · ")}</p>
                <StatusLine code={item.status} />
                <DimensionList dimensions={byCase.get(item.id)?.dimensions} />
                <DecisionLine decision={decisions[caseIds.indexOf(item.id)]?.data?.at(-1)} />
                <ResponsibilityList routing={byCase.get(item.id)?.routing_snapshot} />
                {item.latitude != null && item.longitude != null ? <p>{item.latitude}, {item.longitude}</p> : <p>{t("noMapPoint")}</p>}
              </li>
            ))}
          </ul> : null}
          {listOpen && cases.data?.length === 0 ? <EmptyState title={t("map")} message={t("emptyMap")} /> : null}
        </details>
      </Surface>
    </div>
  )
}

type MapPoint = { id: string; latitude: number; longitude: number; label: string; status: string; physical: string; cited: string; openWork: string; decision: string; href?: string; color: string }

function CivicMap({ points, center, styleUrl }: { points: MapPoint[]; center?: { latitude: number; longitude: number }; styleUrl: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const navigateRef = useRef(navigate)
  navigateRef.current = navigate
  const holder = useRef<HTMLDivElement>(null)
  const pointsRef = useRef(points)
  pointsRef.current = points
  const signature = points.map((point) => `${point.id}:${point.longitude}:${point.latitude}:${point.status}:${point.physical}:${point.cited}:${point.openWork}:${point.decision}`).join("|")
  const [failed, setFailed] = useState(false)
  const view = points[0] ? { latitude: points[0].latitude, longitude: points[0].longitude } : center
  useEffect(() => {
    const current = pointsRef.current
    if (!view) return
    let map: { remove: () => void } | undefined
    let cancelled = false
    void import("maplibre-gl").then(async (maplibre) => {
      await import("maplibre-gl/dist/maplibre-gl.css")
      if (cancelled || !holder.current) return
      const instance = new maplibre.Map({ container: holder.current, style: styleUrl, center: [view.longitude, view.latitude], zoom: current.length > 0 ? 12.5 : 11.5, pitch: 52, bearing: -18, attributionControl: false })
      instance.addControl(new maplibre.NavigationControl({ visualizePitch: true }), "top-right")
      instance.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-right")
      instance.on("error", () => setFailed(true))
      for (const point of current) {
        const marker = new maplibre.Marker({ color: point.color })
        const content = document.createElement("div")
        content.className = "grid gap-1"
        if (point.href) {
          const link = document.createElement("a")
          link.href = point.href
          link.textContent = point.label
          const href = point.href
          link.addEventListener("click", (event) => { event.preventDefault(); navigateRef.current(href) })
          content.append(link)
        } else {
          const title = document.createElement("p")
          title.textContent = point.label
          content.append(title)
        }
        for (const line of [point.status, point.physical, point.cited, point.decision, point.openWork]) {
          if (!line) continue
          const paragraph = document.createElement("p")
          paragraph.textContent = line
          content.append(paragraph)
        }
        const element = marker.getElement()
        element.setAttribute("aria-hidden", "true")
        element.tabIndex = -1
        marker.setLngLat([point.longitude, point.latitude]).setPopup(new maplibre.Popup({ offset: 24 }).setDOMContent(content)).addTo(instance)
      }
      map = instance
    }).catch(() => setFailed(true))
    return () => { cancelled = true; map?.remove() }
  }, [signature, styleUrl, view?.latitude, view?.longitude])
  if (failed) return <p>{t("mapFailed")}</p>
  return (
    <div className="relative min-w-0">
      <div ref={holder} className="h-[520px] overflow-hidden bg-elevated sm:h-[640px]" />
      <p className="absolute bottom-3 right-3 rounded-full bg-white/90 px-3 py-1 text-xs text-muted shadow-civic-sm">{t("mapAttribution")}</p>
    </div>
  )
}

export function LocationMap({ latitude, longitude, label }: { latitude: number; longitude: number; label: string }) {
  const { t } = useTranslation()
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const holder = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)
  const styleUrl = capabilities.data?.maps.style_url
  useEffect(() => {
    if (!styleUrl) return
    let map: { remove: () => void } | undefined
    let cancelled = false
    void import("maplibre-gl").then(async (maplibre) => {
      await import("maplibre-gl/dist/maplibre-gl.css")
      if (cancelled || !holder.current) return
      const instance = new maplibre.Map({ container: holder.current, style: styleUrl, center: [longitude, latitude], zoom: 15 })
      instance.on("error", () => setFailed(true))
      const marker = new maplibre.Marker({ color: "#087F78" })
      marker.getElement().setAttribute("aria-label", label)
      marker.setLngLat([longitude, latitude]).addTo(instance)
      map = instance
    }).catch(() => setFailed(true))
    return () => { cancelled = true; map?.remove() }
  }, [latitude, longitude, label, styleUrl])
  if (!styleUrl && capabilities.isLoading) return <p>{t("loading")}</p>
  if (!styleUrl) return <p>{t("mapFailed")}</p>
  if (failed) return <p>{t("mapFailed")}</p>
  return (
    <div className="min-w-0">
      <div ref={holder} className="h-64 overflow-hidden rounded-2xl bg-[#f6f7f9]" />
      <p className="mt-2 text-sm text-muted">{t("mapAttribution")}</p>
    </div>
  )
}

export function PointPicker({ latitude, longitude, onPick }: { latitude: number | null; longitude: number | null; onPick: (latitude: number, longitude: number) => void }) {
  const { t } = useTranslation()
  const id = useAuth((state) => state.principal?.id)
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const cases = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseSummary[]>("/api/v1/cases") })
  const known = (cases.data ?? []).find((item) => item.latitude != null && item.longitude != null)
  const center = capabilities.data?.maps.default_center
  const anchorRef = useRef<{ latitude: number; longitude: number } | null>(null)
  if (!anchorRef.current) {
    if (latitude != null && longitude != null) anchorRef.current = { latitude, longitude }
    else if (known?.latitude != null && known.longitude != null) anchorRef.current = { latitude: known.latitude, longitude: known.longitude }
    else if (center) anchorRef.current = { latitude: center.latitude, longitude: center.longitude }
  }
  if (!anchorRef.current) {
    if (capabilities.isLoading) return <p>{t("loading")}</p>
    return <p>{t("draftNoPoint")}</p>
  }
  const styleUrl = capabilities.data?.maps.style_url
  return (
    <div className="grid gap-2">
      <p>{t("chooseOnMap")}</p>
      <PickMap anchor={anchorRef.current} latitude={latitude} longitude={longitude} styleUrl={styleUrl} onPick={onPick} />
    </div>
  )
}

function PickMap({ anchor, latitude, longitude, styleUrl, onPick }: { anchor: { latitude: number; longitude: number }; latitude: number | null; longitude: number | null; styleUrl?: string; onPick: (latitude: number, longitude: number) => void }) {
  const { t } = useTranslation()
  const holder = useRef<HTMLDivElement>(null)
  const onPickRef = useRef(onPick)
  onPickRef.current = onPick
  const marker = useRef<{ setLngLat: (coordinates: [number, number]) => void; remove: () => void } | null>(null)
  const mapRef = useRef<{ remove: () => void } | null>(null)
  const [failed, setFailed] = useState(false)
  const [ready, setReady] = useState(0)
  useEffect(() => {
    if (!styleUrl) return
    const view = anchor
    let cancelled = false
    void import("maplibre-gl").then(async (maplibre) => {
      await import("maplibre-gl/dist/maplibre-gl.css")
      if (cancelled || !holder.current) return
      const instance = new maplibre.Map({ container: holder.current, style: styleUrl, center: [view.longitude, view.latitude], zoom: 14 })
      instance.on("error", () => setFailed(true))
      instance.on("click", (event) => onPickRef.current(event.lngLat.lat, event.lngLat.lng))
      mapRef.current = instance
      setReady((value) => value + 1)
    }).catch(() => setFailed(true))
    return () => {
      cancelled = true
      marker.current?.remove()
      marker.current = null
      mapRef.current?.remove()
      mapRef.current = null
    }
  }, [anchor, styleUrl])
  useEffect(() => {
    const map = mapRef.current
    if (!map || latitude == null || longitude == null) {
      marker.current?.remove()
      marker.current = null
      return
    }
    void import("maplibre-gl").then((maplibre) => {
      if (mapRef.current !== map) return
      if (!marker.current) marker.current = new maplibre.Marker({ color: "#087F78" }).setLngLat([longitude, latitude]).addTo(map as never)
      else marker.current.setLngLat([longitude, latitude])
    }).catch(() => setFailed(true))
  }, [latitude, longitude, ready])
  if (!styleUrl) return <p>{t("loading")}</p>
  if (failed) return <p>{t("mapFailed")}</p>
  return (
    <div className="min-w-0">
      <div ref={holder} className="h-64 overflow-hidden rounded-2xl bg-[#f6f7f9]" />
      <p className="mt-2 text-sm text-muted">{t("mapAttribution")}</p>
    </div>
  )
}
