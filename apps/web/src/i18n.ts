import i18n from "i18next"
import { initReactI18next } from "react-i18next"
import { en } from "./locales/en"
import { hi } from "./locales/hi"
import { kn } from "./locales/kn"
import { plain } from "./locales/plain"

const interfaceStorageKey = "nagarsuno.interface"
const resources = {
  en: { translation: { ...en, ...plain.en } },
  hi: { translation: { ...hi, ...plain.hi } },
  kn: { translation: { ...kn, ...plain.kn } },
}

export const interfaceLanguages = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "kn", label: "ಕನ್ನಡ" },
] as const

export type InterfaceLanguageCode = (typeof interfaceLanguages)[number]["code"]

const supportedInterfaceLanguages = new Set<InterfaceLanguageCode>(interfaceLanguages.map((language) => language.code))

export function normalizeInterfaceLanguage(value: string | null | undefined): InterfaceLanguageCode | null {
  if (!value) return null
  try {
    const [canonical] = Intl.getCanonicalLocales(value)
    const language = new Intl.Locale(canonical).language
    return supportedInterfaceLanguages.has(language as InterfaceLanguageCode) ? language as InterfaceLanguageCode : null
  } catch {
    return null
  }
}

export function resolveInterfaceLanguage({ stored, candidates = [] }: { stored?: string | null; candidates?: readonly string[] } = {}): InterfaceLanguageCode {
  const chosen = normalizeInterfaceLanguage(stored)
  if (chosen) return chosen
  for (const candidate of candidates) {
    const supported = normalizeInterfaceLanguage(candidate)
    if (supported) return supported
  }
  return "en"
}

export function currentInterfaceLanguage(value: string | null | undefined): InterfaceLanguageCode {
  return normalizeInterfaceLanguage(value) ?? "en"
}

function storageValue(storage: Storage | undefined, key: string) {
  try {
    return storage?.getItem(key) ?? null
  } catch {
    return null
  }
}

function setStorageValue(storage: Storage | undefined, key: string, value: string) {
  try {
    storage?.setItem(key, value)
  } catch {
    // Private browsing and locked-down webviews can reject storage writes.
  }
}

function persistedInterfaceLanguage() {
  if (typeof window === "undefined") return null
  return storageValue(window.localStorage, interfaceStorageKey) ?? storageValue(window.sessionStorage, interfaceStorageKey)
}

function browserLanguageCandidates() {
  if (typeof navigator === "undefined") return []
  return [...(navigator.languages ?? []), navigator.language].filter(Boolean)
}

void i18n.use(initReactI18next).init({
  resources,
  lng: resolveInterfaceLanguage({ stored: persistedInterfaceLanguage(), candidates: browserLanguageCandidates() }),
  fallbackLng: "en",
  keySeparator: false,
  interpolation: { escapeValue: false },
})

i18n.on("languageChanged", (language) => {
  const supported = normalizeInterfaceLanguage(language) ?? "en"
  document.documentElement.lang = supported
  if (typeof window !== "undefined") {
    setStorageValue(window.localStorage, interfaceStorageKey, supported)
    setStorageValue(window.sessionStorage, interfaceStorageKey, supported)
  }
})
document.documentElement.lang = normalizeInterfaceLanguage(i18n.language) ?? "en"

export default i18n
