import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"
import { StepIndicator } from "./step-indicator"

const Icon = () => null
const steps = [
  { id: "what", label: "What happened", icon: Icon },
  { id: "where", label: "Where", icon: Icon },
  { id: "check", label: "Check", icon: Icon },
]

describe("StepIndicator", () => {
  it("marks the current step for assistive technology and shows its label without hover", () => {
    const html = renderToStaticMarkup(<StepIndicator steps={steps} current={1} label="Report progress" />)

    expect(html).toContain('aria-label="Report progress"')
    expect(html.match(/aria-current="step"/g)).toHaveLength(1)
    expect(html).toMatch(/aria-current="step"[^>]*><span class="sr-only">2\. Where<\/span>/)
    expect(html).toContain("2 / 3")
  })
})
