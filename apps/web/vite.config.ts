import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { defineConfig } from "vitest/config"

const here = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(here, "src") } },
  server: {
    allowedHosts: (() => {
      const raw = process.env.VITE_ALLOWED_HOSTS?.trim()
      if (!raw) return undefined
      if (raw.toLowerCase() === "all") return true
      const hosts = raw.split(",").map((value) => value.trim()).filter(Boolean)
      return hosts.length ? hosts : undefined
    })(),
    proxy: {
      "/api/copilotkit": "http://127.0.0.1:8200",
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    exclude: ["e2e/**", "node_modules/**", "dist/**"],
    globals: true,
  },
})
