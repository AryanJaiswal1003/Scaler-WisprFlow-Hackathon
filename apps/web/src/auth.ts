import { create } from "zustand"
import type { Principal } from "./domain"

type AuthState = {
  principal: Principal | null
  ready: boolean
  setPrincipal: (principal: Principal | null) => void
  setReady: (ready: boolean) => void
}

export const useAuth = create<AuthState>((set) => ({
  principal: null,
  ready: false,
  setPrincipal: (principal) => set({ principal }),
  setReady: (ready) => set({ ready }),
}))
