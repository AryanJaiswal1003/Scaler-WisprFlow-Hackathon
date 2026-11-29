import type { QueryClient } from "@tanstack/react-query"
import type { Principal } from "../domain"
import { api, clearSession } from "./api"

export function signOut(queryClient: QueryClient, setPrincipal: (principal: Principal | null) => void) {
  return async () => {
    try { await api("/api/v1/auth/logout", { method: "POST" }) } catch { /* the local session still ends */ }
    clearSession()
    setPrincipal(null)
    queryClient.clear()
  }
}
