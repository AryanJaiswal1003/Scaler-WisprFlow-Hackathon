import { useQuery, useQueryClient } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { useTranslation } from "react-i18next"
import { Bell, ClipboardList, House, Map as MapIcon, MessageSquarePlus } from "lucide-react"
import { Navigate, Outlet } from "react-router-dom"
import { useAuth } from "../auth"
import { codeLabel } from "../components/form"
import { AppFrame } from "../components/ui"
import type { Capabilities, NotificationItem } from "../domain"
import { api } from "../services/api"
import { useLiveEvents } from "../services/live"
import { signOut } from "../services/session"

export function Require({ roles, children }: { roles: string[]; children: ReactNode }) {
  const principal = useAuth((state) => state.principal)
  if (!principal) return <Navigate to="/" replace />
  if (!roles.includes(principal.role)) return <Navigate to="/" replace />
  return children
}

export function CitizenShell() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const setPrincipal = useAuth((state) => state.setPrincipal)
  const email = useAuth((state) => state.principal?.email)
  const role = useAuth((state) => state.principal?.role)
  const id = useAuth((state) => state.principal?.id)
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const live = capabilities.data?.events.sse === true
  useLiveEvents(live && id ? "/api/v1/events/stream" : null, (name) => {
    if (name === "notifications.sync") void queryClient.invalidateQueries({ queryKey: ["notifications", id] })
  })
  const notifications = useQuery({ queryKey: ["notifications", id], queryFn: () => api<NotificationItem[]>("/api/v1/notifications"), refetchInterval: live ? false : 20000 })
  const unread = (notifications.data ?? []).filter((item) => !item.read_at).length
  return (
    <AppFrame title={t("product")} home="/app" links={[
      { to: "/app", label: t("c_navHome"), end: true, icon: House },
      { to: "/app/report", label: t("c_navReport"), icon: MessageSquarePlus },
      { to: "/app/map", label: t("c_navMap"), icon: MapIcon },
      { to: "/app/notifications", label: unread > 0 ? `${t("c_navUpdates")} (${unread})` : t("c_navUpdates"), shortLabel: t("c_navUpdates"), icon: Bell, badge: unread },
    ]} menu={{
      label: t("c_account"),
      detail: email ? `${email} · ${codeLabel(t, "role", role)}` : undefined,
      items: [
        { to: "/app/privacy", label: t("privacy") },
        { to: "/app/data", label: t("yourData") },
        { to: "/app/memory", label: t("memory") },
      ],
      signOut: t("signOut"),
      onSignOut: () => void signOut(queryClient, setPrincipal)().then(() => { window.location.assign("/") }),
    }}>
      <Outlet />
    </AppFrame>
  )
}

export function OfficerShell() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const setPrincipal = useAuth((state) => state.setPrincipal)
  const email = useAuth((state) => state.principal?.email)
  const role = useAuth((state) => state.principal?.role)
  const id = useAuth((state) => state.principal?.id)
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/v1/system/capabilities") })
  const live = capabilities.data?.events.sse === true
  useLiveEvents(live && id ? "/api/v1/events/stream" : null, (name) => {
    if (name === "notifications.sync") void queryClient.invalidateQueries({ queryKey: ["notifications", id] })
  })
  const notifications = useQuery({ queryKey: ["notifications", id], queryFn: () => api<NotificationItem[]>("/api/v1/notifications"), refetchInterval: live ? false : 20000 })
  const unread = (notifications.data ?? []).filter((item) => !item.read_at).length
  return (
    <AppFrame title={t("product")} home="/officer" links={[
      { to: "/officer", label: t("officerDesk"), end: true, icon: ClipboardList },
      { to: "/officer/notifications", label: unread > 0 ? `${t("c_navUpdates")} (${unread})` : t("c_navUpdates"), shortLabel: t("c_navUpdates"), icon: Bell, badge: unread },
    ]} menu={{
      label: t("c_account"),
      detail: email ? `${email} · ${codeLabel(t, "role", role)}` : undefined,
      items: [],
      signOut: t("signOut"),
      onSignOut: () => void signOut(queryClient, setPrincipal)().then(() => { window.location.assign("/") }),
    }}>
      <Outlet />
    </AppFrame>
  )
}
