import "@fontsource/noto-sans/400.css"
import "@fontsource/noto-sans/600.css"
import "@fontsource/noto-sans-devanagari/400.css"
import "@fontsource/noto-sans-devanagari/600.css"
import "@fontsource/noto-sans-kannada/400.css"
import "@fontsource/noto-sans-kannada/600.css"
import "@fontsource/source-serif-4/400.css"
import "@fontsource/source-serif-4/600.css"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { StrictMode, useEffect } from "react"
import { createRoot } from "react-dom/client"
import { useTranslation } from "react-i18next"
import { RouterProvider } from "react-router-dom"
import { useAuth } from "./auth"
import "./i18n"
import { router } from "./app/router"
import { api, clearSession, restoreSession } from "./services/api"
import type { Principal } from "./domain"
import "@copilotkit/react-core/v2/styles.css"
import "./styles.css"

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })

function Boot() {
  const { t } = useTranslation()
  const ready = useAuth((state) => state.ready)
  const setReady = useAuth((state) => state.setReady)
  const setPrincipal = useAuth((state) => state.setPrincipal)
  useEffect(() => {
    restoreSession().then(async (ok) => {
      if (!ok) {
        setPrincipal(null)
        setReady(true)
        return
      }
      try {
        setPrincipal(await api<Principal>("/api/v1/users/me"))
      } catch {
        clearSession()
        setPrincipal(null)
      }
      setReady(true)
    })
  }, [setPrincipal, setReady])
  if (!ready) return <p className="p-8">{t("loading")}</p>
  return <RouterProvider router={router} />
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <Boot />
    </QueryClientProvider>
  </StrictMode>,
)
