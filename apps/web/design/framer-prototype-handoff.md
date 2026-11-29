# NagarSuno Framer Prototype Handoff

Figma source: https://www.figma.com/design/X0W2LldCHwkZl5Jq1ed5Yg

## Prototype Model

Use the Figma frames as the visual source and wire the prototype as a citizen-first flow:

1. `Citizen Mobile / Voice-first home`
2. `Citizen Mobile / Guided intake`
3. `Citizen Mobile / Case status and proof`
4. `Citizen Desktop / Public map pinboard`
5. `Officer Desktop / Task board`
6. `Officer Desktop / Case detail and dependency graph`
7. `Analytics Desktop / Progress graph and sliders`

## Interactions

- Voice composer: tap expands the black composer into the listening waveform, then reveals transcript preview before navigation to guided intake.
- Evidence pins: tap opens proof details with citizen evidence, officer evidence, latest check, and limitations.
- Progress rail: tap each step to reveal the stored backend event behind that stage; do not imply physical repair unless the API state says so.
- Public map: map pins open coarse public report cards; private addresses and complaint text stay hidden.
- Officer board: status filter changes visible cards; task cards expand for acknowledge, correction, upload, and completion actions.
- Analytics board: graph points reveal stored counts and limitations; sliders are visual controls for scope and density only until backed by API parameters.

## Framer Components

- `CitizenActionComposer`
- `IssuePinCard`
- `ProgressRail`
- `ProofStack`
- `DependencyGraphCard`
- `OfficerTaskCard`
- `CivicAnalyticsBoard`

## Rules

- Bind prototype copy to real backend states and capability flags.
- Keep labels multilingual-ready and large enough for low-literacy, mobile-first use.
- Do not add keyword inference, hidden routing logic, fake submission success, or simulated government references in the prototype.
