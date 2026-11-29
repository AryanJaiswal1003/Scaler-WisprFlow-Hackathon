export function codeLabel(t: (key: string, options?: { defaultValue?: string }) => string, prefix: string, code?: string | null) {
  if (!code) return ""
  return t(`${prefix}_${code}`, { defaultValue: code })
}

export function textValue(t: (key: string, options?: { defaultValue?: string }) => string, code?: string | null) {
  return codeLabel(t, "status", code)
}

export function eventLabel(t: (key: string, options?: { defaultValue?: string }) => string, kind?: string | null, officer = false) {
  if (officer && kind) {
    const specific = t(`officer_event_${kind}`, { defaultValue: "" })
    if (specific) return specific
  }
  return codeLabel(t, "event", kind)
}

export const control = "min-h-12 w-full min-w-0 rounded-2xl border border-transparent bg-[#f3f4f6] px-4"
