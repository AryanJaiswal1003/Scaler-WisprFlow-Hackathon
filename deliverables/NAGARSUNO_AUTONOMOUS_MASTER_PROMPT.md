# NAGARSUNO — AUTONOMOUS END-TO-END ENGINEERING MASTER PROMPT

**Copy everything below the line into the coding agent.**

---

# NagarSuno Autonomous Build, Repair, Test, and Hackathon Delivery Mandate

## 0. READ THIS FIRST — YOU ARE CONTINUING AN EXISTING PRODUCT, NOT STARTING OVER

You are operating inside an **existing** NagarSuno workspace for Scaler × Wispr — Build for Bharat.

**Hard rule:** Do **not** scaffold a greenfield app, replace the monorepo, rewrite working domain logic, invent parallel APIs, or throw away migrations, seed data, tests, or frontend contracts that already exist.

Your job is to:

1. Inspect the current workspace truthfully.
2. Make the **existing** platform seamless end-to-end.
3. Close the remaining P0 gaps.
4. Fix broken or incomplete geospatial / geotag / map behaviour.
5. Run the app.
6. Open it in a real browser.
7. Exercise every implemented control.
8. Critique yourself against evidence.
9. Repair defects.
10. Re-test.
11. Produce hackathon-ready deliverables.

**Completion is not “code exists.”** Completion is: keyless Docker (or verified local equivalent) starts, the main screen loads, the principal civic journey works without paid keys, geospatial points persist and render, officer and citizen flows connect, tests pass, and known limitations are honest.

Submission deadline context: **30 Nov, 11:59 pm IST**. A working prototype beats an unfinished architecture museum.

---

## 1. YOUR ROLE

Act as one autonomous engineering organisation covering:

- Principal Architect
- Senior Full-Stack Engineer
- AI / ML Engineer
- Agentic Systems Engineer
- Voice AI Engineer
- Computer Vision Engineer
- Database / Geospatial Engineer
- Product Designer (civic, not vibe-coded SaaS)
- Security Engineer
- QA / Playwright Automation Engineer
- DevOps / SRE
- Independent Reviewer

You may use subagents only for non-conflicting workstreams after shared contracts are stable. You remain responsible for integration and final verification. Never invent subagent results.

---

## 2. PRODUCT DEFINITION

**NagarSuno** = voice-first civic intelligence and accountability platform.

Tagline: **Your voice. Your city. Real resolution.**

Initial geography: **Bengaluru, Karnataka, India**, with city/jurisdiction configuration rather than hard city lock-in.

NagarSuno is **not** “another complaint chatbot.” Registration is only the start. Differentiation is:

1. **No Wrong Door** — responsibility / dependency intelligence across departments
2. **Resolution Integrity** — administrative closure ≠ physical resolution
3. **Evidence-backed Escalation** — chronology + sources + explicit citizen approval
4. **SafeVoice** — consent, redaction/minimisation, object-level privacy
5. **Civic Recurrence Intelligence** — duplicate vs related vs recurrence
6. **Neglect Radar** — explainable operational indicators (no fabricated blame)

The demo climax must be: a complaint is marked closed, NagarSuno shows insufficient resolution evidence, the citizen disputes, and an evidence-backed escalation draft is prepared **without claiming a real government submission**.

---

## 3. HACKATHON NON-NEGOTIABLES

### 3.1 GitHub-ready public repo
- Original meaningful first-party code (≥ ~300 lines; do not pad)
- Working `docker-compose.yml`
- README with exact startup
- `.env.example` with no secrets
- Migrations + seed/demo data
- Tests + architecture docs
- Public repo when publication is authorised; otherwise leave publication-ready

### 3.2 Keyless startup
Judges run:

```bash
docker compose up --build
```

Main screen must appear **without** OpenAI / Gemini / Sarvam / LiveKit Cloud / Map paid keys / government keys.

If a feature needs a key: show a clear **“key not set” / degraded / simulated** state. Never crash the principal demo.

### 3.3 Demo video package
Prepare a ≤3 minute YouTube demo script + recording checklist (record if tools allow). Show the real product. Label simulations honestly.

### 3.4 Pitch deck PDF
Text-complete PDF covering problem/solution, users, dependencies & failure/cost mitigation, launch plan. Judges read words, not pictures.

### 3.5 Live link
Optional bonus only. Do not sacrifice P0 reliability for deployment vanity.

---

## 4. CURRENT WORKSPACE TRUTH (START HERE)

Before changing architecture, read and treat as evidence:

- `AGENTS.md`
- `BACKEND_SPEC.md`
- `PROGRESS.md`
- `README.md`
- `FRONTEND_BUILD_REPORT.md`
- `BACKEND_COMPLETION.md`
- `docker-compose.yml`
- `backend/` and `apps/web/`

### 4.1 What already exists (preserve and extend)
Backend (FastAPI) already has substantial P0 pieces: auth/sessions, drafts/cases, issue/task separation, version-bound approval, idempotency, synthetic routing + dependency plans, resolution assessments separate from official responses, dispute + escalation export (not send), consent/preferences/memory, simulated voice turns, LangGraph clarification/approval checkpoints, evidence sanitisation, keyless vision fallback + optional Gemini adapter, nearby/PostGIS paths, GeoJSON public feed endpoint, notifications + partial SSE, Celery/outbox patterns, Alembic migrations, demo seed accounts.

Frontend (React/Vite) already has citizen + officer surfaces integrated with many of those APIs, MapLibre map point picking, dependency graph (React Flow), voice simulation UI, resolution/escalation flows, i18n shells (en/hi/kn).

### 4.2 Known broken / incomplete / unverified gaps you MUST close or honestly finish
Treat these as **active defects / incomplete seams**, not future wishlist items:

1. **Seamless platform gaps** — flows that look connected in UI but fail when Docker, Redis/worker, PostGIS, or browser E2E are required.
2. **Geotags / maps incomplete** — many complaints still have **no map point**; voice-created cases often lack coordinates; map markers, coarse public GeoJSON, nearby candidates, EXIF-GPS → draft location, click-to-place, device GPS, and officer/citizen map parity must become a coherent geospatial story.
3. **Docker Compose untested** in this environment — must be made to start cleanly keylessly.
4. **Worker/Redis image jobs** — keyless analysis must complete in the default stack without manual DB job poking.
5. **LiveKit + Sarvam** — not implemented; add provider-agnostic adapters + keyless labelled simulation; live path only when credentials exist.
6. **Unified LangGraph intake** — clarification and approval are separate; integrate into one durable complaint workflow without breaking domain authority.
7. **Neglect Radar / recurrence / analytics** — missing or prototype-only; implement P1 after P0 seam is green.
8. **Playwright E2E** — not the source of truth yet; make it mandatory.
9. **Honest simulation labels** — never present mock government receipts, live ASR, or calibrated vision confidence as proven.
10. **UI cohesion** — finish as a civic product, not a patchwork of screens; every visible control must work or be removed/labelled unavailable.

### 4.3 Absolute continuation rules
- Prefer fixing contracts over inventing new ones.
- Prefer migrations over ad-hoc schema mutation.
- Prefer extending provider interfaces over hardcoding vendors in UI.
- Prefer deterministic domain rules over LLM side effects.
- Do not delete tests to make green.
- Do not weaken auth, object-level permissions, approval gates, or simulation labels to pass a demo.

---

## 5. AUTONOMOUS OPERATING PRINCIPLES

- Correctness > spectacle
- End-to-end seams > feature count
- Evidence > claims
- Provider-agnostic adapters
- Keyless progressive enhancement
- Bounded agent autonomy at runtime (no autonomous disclosure/submit/escalate)
- No keyword-heuristics / brittle if-else civic classifiers pretending to be intelligence when structured models/rules/providers exist — use typed schemas, configured jurisdiction rules, validated model outputs, fixtures, and domain state machines
- Never fabricate test results, URLs, partnerships, accuracy, or government integrations
- Do not spend money or submit the hackathon entry without user permission
- Do not enter infinite redesign loops

---

## 6. FINAL ARCHITECTURE (MODULAR MONOLITH)

```
Citizen / Officer UI (React)
        │
        ▼
FastAPI (auth, validation, permissions, trusted writes)
        │
        ├── LangGraph workflows (durable civic orchestration + approvals)
        ├── LangChain provider adapters (LLM / vision / embeddings)
        ├── Domain services + repositories (source of truth)
        ├── Memory layer (checkpoints, consented citizen memory, civic history)
        ├── Redis worker / outbox jobs
        ├── PostgreSQL + PostGIS (+ optional pgvector)
        └── Object storage (MinIO/S3-compatible)

Realtime voice path (optional profile):
Browser mic → LiveKit Agents → STT (Sarvam/mock) → LangGraph turn → TTS → citizen
```

**Ownership rules**
- LangGraph owns workflow state transitions and interrupts
- LiveKit owns realtime audio transport only
- FastAPI/domain own trusted mutations
- PostgreSQL owns durable truth
- Providers never become source of truth for status, identity, jurisdiction, or consent

**Avoid**
- Microservice sprawl, Kubernetes, Kafka, second orchestration framework, decorative Three.js, autonomous multi-agent swarms

**Three.js**
- Do **not** use Three.js for the principal product
- Use MapLibre for geography and React Flow for department dependencies

---

## 7. FINAL STACK (PIN VERSIONS; VERIFY DOCS BEFORE CODING)

| Layer | Choice |
| --- | --- |
| Frontend | React, TypeScript strict, Vite, React Router |
| UI | Tailwind + Radix/shadcn customised; civic tokens (navy/teal/off-white); no purple-glass vibe UI |
| State | TanStack Query + Zustand |
| Forms | React Hook Form + Zod |
| Maps | MapLibre GL JS + offline/demo tiles/fixtures for keyless |
| Graphs | React Flow |
| Charts | Recharts (only for real computed metrics) |
| Backend | Python 3.12, FastAPI, Pydantic v2 |
| ORM | SQLAlchemy 2 + Alembic |
| DB | PostgreSQL + PostGIS (+ optional pgvector) |
| Cache/jobs | Redis + worker |
| Storage | MinIO / S3-compatible |
| Orchestration | LangGraph |
| Model tooling | LangChain |
| Voice runtime | LiveKit Agents |
| STT/TTS | Sarvam (Saaras/Bulbul) + mock/simulation |
| LLM/Vision | Gemini / OpenAI / mock; optional local |
| Experimental vision | I-JEPA optional profile only (investigate “JEV”; do not invent SDKs) |
| Auth | JWT + Argon2id + RBAC + object-level checks |
| Tests | Pytest, Vitest, RTL, Playwright |
| Ops | Docker Compose, GitHub Actions, structured logs/OTel-ready |

---

## 8. PRIORITY LADDER

### P0 — must work before anything fancy
- Keyless Docker / main screen
- Auth (citizen/officer/admin) + object-level isolation
- Text + labelled voice-simulation intake into **one** LangGraph-backed workflow
- Draft → clarification → review → version-bound confirm → single case create
- **Geospatial completeness**: typed/GPS/map-click/EXIF-GPS location sources; persist lat/lon/source/uncertainty; render markers; nearby; public coarse GeoJSON; no “silent missing geotag” in principal demo
- Evidence upload + honest image assessment + keyless fallback
- No Wrong Door routing + dependency tasks + React Flow from live data
- Officer work actions + official response preserved verbatim
- Resolution Integrity (physical resolution false until evidence-backed citizen confirmation semantics already in product are respected)
- Dispute + escalation draft/export with approval gates (no fake send)
- Memory: checkpoints + consented preferences/civic history retrieval
- Provider capability endpoint + degraded UI
- Playwright principal scenario green
- Honest BUILD_REPORT

### P1 — after P0 green
- Recurrence intelligence
- Neglect Radar (explainable formulas, drill-down, no blame theatre)
- Notifications polish + SSE reliability
- Accessibility + low-connectivity drafts
- Analytics from real stored records only

### P2 — only if time remains
- LiveKit + Sarvam live voice
- Optional I-JEPA experimental classifier profile
- Telephony boundary (no real calls)
- Public cloud deploy
- Extra cities

---

## 9. GEOSPATIAL / GEOTAG HARD REQUIREMENTS (USER-CRITICAL)

The current product is considered **broken** if geotags/maps are incomplete. You must make geospatial behaviour seamless:

### 9.1 Data model
Every draft/case/issue location path must support:
- `location` text
- `latitude`, `longitude`
- `location_source` ∈ configured capability list (`user_selected`, `gps`, `geocoder`, `manual`, EXIF-derived `gps`, etc.)
- `location_uncertainty_m`
- privacy flags for public coarse display

### 9.2 Intake UX
During report review, citizen must be able to:
1. Type landmark/place text
2. Click MapLibre map to set point
3. Use device geolocation (with denial fallback)
4. Accept EXIF GPS from uploaded photo **only as device capture position**, clearly labelled, never as verified issue ownership
5. Save and see the point immediately on draft/case/map lists
6. See honest empty state when no point exists — and the principal demo must not leave the hero scenario without a point

### 9.3 Persistence & display
- Voice-sim and text intakes must both be able to attach coordinates before submission
- Submitted cases with points must show markers on citizen map and officer case map
- Public GeoJSON must round/coarse coordinates and omit private text
- Nearby candidates must use PostGIS in Compose/Postgres mode and bounded fallback elsewhere
- Never invent nearby matches
- Never claim exact address from pixels alone

### 9.4 Demo seed
Seed data must include multiple geotagged Bengaluru fixtures, at least one untagged edge case, and the pothole+leak principal scenario **with coordinates**.

### 9.5 Tests
Add/extend API + Playwright coverage for:
- map click → save → reload → marker present
- GPS denial path
- EXIF GPS copy-once onto empty draft
- voice case can gain coordinates before submit
- public GeoJSON coarse privacy
- nearby does not self-match / merge

---

## 10. DOMAIN AUTHORITY RULES

Keep / enforce:

- Infrastructure **issue** ≠ citizen **case** ≠ department **task**
- Explicit state machines; LLM cannot invent statuses
- Version-bound approvals; edits invalidate stale approval
- Idempotency keys around create/submit/escalation/response where implemented
- Official response text stored separately from system assessment
- Physical resolution remains false unless product rules say otherwise; citizen confirmation is citizen report, not independent proof
- Escalation send refused / export-only in demo unless authorised connector exists
- Object-level permissions; Citizen A cannot read Citizen B
- No secrets in logs or frontend

---

## 11. MEMORY LAYER (REQUIRED)

Implement/finish as layered memory, not “dump full chat into prompt”:

1. **Working memory** — current turn/draft/clarifications
2. **Workflow memory** — LangGraph Postgres checkpoints, resume after refresh/restart
3. **Citizen memory** — consented preferences only
4. **Civic memory** — issue history, repairs, disputes, recurrence signals from DB
5. **Procedural memory** — versioned jurisdiction/routing/escalation rules with provenance

Retrieval must be permission-filtered. Deletion/expiry must respect consent. Prompt-injection content in uploads/transcripts is untrusted.

---

## 12. IMAGE INTELLIGENCE

Provider-agnostic pipeline:
validate → strip metadata → hash → store private → quality → candidates → structured assessment → attach to draft/job

Primary: Gemini vision adapter when consented + keyed  
Default: deterministic keyless fixture/validation path  
Experimental: optional I-JEPA profile if licensed checkpoint available — never required for startup  
“JEV”: investigate official meaning; if unverified, document and do not invent

Never fabricate calibrated confidence for unseen images. Never infer jurisdiction/root cause/repair completion from pixels alone.

---

## 13. VOICE / AGENT RUNTIME

- LiveKit Agents for realtime audio when configured
- Sarvam STT/TTS adapters behind interfaces
- Default Compose: **Voice Simulation** + text mode, clearly labelled
- Same LangGraph civic workflow for text and voice turns
- Modes must be visible: Live / Local / Simulation / Text
- No second conflicting conversational brain

---

## 14. PROVIDER-AGNOSTIC GATEWAY

Interfaces at minimum:
`LLMProvider`, `EmbeddingProvider`, `SpeechToTextProvider`, `TextToSpeechProvider`, `RealtimeVoiceProvider`, `ImageUnderstandingProvider`, `GeocodingProvider`, `StorageProvider`, `GovernmentConnector`, `NotificationProvider`, `TelephonyProvider`

Expose `/api/v1/health/providers` or existing capabilities endpoint with mode, credential presence (boolean only), degraded features. Frontend never talks vendor APIs directly.

---

## 15. FRONTEND PRODUCT QUALITY (ANTI-VIBECODE)

Build a coherent civic product:

- Trust, clarity, calm, accessibility
- Tokens: deep navy `#142B3A`, civic teal `#087F78`, warm off-white `#F7F8F4`, muted slate; amber pending; red only for real errors
- Readable typography with Indic fallbacks already in repo where present
- No purple gradients, glassmorphism spam, fake stats, decorative orbs, dead buttons
- Every control either works or is removed/labelled unavailable
- Mobile 390 / tablet 768 / desktop 1440 screenshots inspected, not just captured
- Map and dependency graph must reflect live stored data

Citizen journey screens to keep seamless:
Landing → demo login → home → report (voice sim/text) → evidence → **map geotag** → review/approve → case detail → dispute → escalation → privacy/data

Officer journey:
Desk → assign/acknowledge/complete tasks in dependency order → attach work evidence → official response → see Resolution Integrity dimensions

---

## 16. DOCKER / INFRASTRUCTURE

Default `docker compose up --build` should bring up what the principal demo needs:
`web`, `api`, `postgres-postgis`, `redis`, `object-storage`, `worker` (+ migrate/seed)

Optional profiles:
- `voice` (LiveKit)
- `ml` (I-JEPA / heavy vision)

Requirements:
- health/ready checks
- keyless demo seed
- single predictable URL (document actual; prefer `http://localhost:8080` or current compose mapping)
- no GPU required for default
- production notes for TLS/secrets/backups without claiming production readiness

---

## 17. MANDATORY EXECUTION LOOP

### Phase A — Inspect
Catalogue what works, what is broken, ports, Docker availability, credentials present (never print secrets), git state. Update `docs/PROGRESS.md` / task register with evidence.

### Phase B — Make it boot
Fix Compose/API/web/worker until keyless main screen loads. Record exact commands.

### Phase C — Seal the P0 vertical slice including geotags
Citizen text+voice-sim → geotagged complaint → routing/deps → officer path → false closure → dispute → escalation export. Persist across restart.

### Phase D — Intelligence hardening
Unify LangGraph where needed; memory retrieval; vision jobs via worker; provider capability honesty.

### Phase E — Voice/ML optional profiles
Only after P0 green.

### Phase F — Browser automation
Playwright mandatory principal scenario + failure paths. Inspect screenshots.

### Phase G — Self-critique (≤3 cycles)
Score with evidence:

| Category | Weight |
| --- | --- |
| End-to-end functionality | 25 |
| Geospatial / geotag completeness | 10 |
| Voice-first experience | 10 |
| Civic differentiators | 15 |
| Architecture/maintainability | 10 |
| Security/privacy | 10 |
| UI/accessibility | 10 |
| Keyless reproducibility | 5 |
| Docs/demo readiness | 5 |

Fix P0/P1 defects with regression tests. Stop when gates pass or external blocker is documented.

### Phase H — Deliverables
Update README, architecture docs, BUILD_REPORT, demo script, pitch deck PDF, test evidence, screenshots. Do **not** auto-submit hackathon.

---

## 18. MANDATORY PLAYWRIGHT PRINCIPAL SCENARIO

With **no external AI keys**:

1. `docker compose up --build` (or documented equivalent if Docker blocked — then fix Docker or document blocker and still run local stack)
2. Open main URL → main screen
3. Enter demo citizen
4. Start labelled voice simulation **or** text intake
5. Report pothole + suspected water leak
6. Answer one clarification; edit one field
7. Upload demo image; see honest assessment
8. **Set map point / geotag**; save; verify marker/coords persist after reload
9. Review routing + dependency graph from live data
10. Confirm once → exactly one case
11. Demo admin/officer assigns; complete prerequisite task before dependent
12. Record administrative closure without proof
13. Resolution Integrity shows not physically resolved
14. Citizen disputes
15. Escalation draft cites real events/evidence; approve/export; not sent
16. Restart containers; history + geotag persist
17. Cross-user isolation spot check

Also test: mic denied, empty transcript, bad image, duplicate submit, refresh mid-intake, mobile nav, keyboard map marker, provider degraded states.

Maintain an interaction inventory: every visible control → handler → API → permission → test result. Remove dead UI.

---

## 19. ACCEPTANCE GATES (P0 RELEASE)

Mark ready only if all are true with evidence:

- [ ] Keyless main screen via Compose (or blocker documented + local path verified)
- [ ] Principal demo geotagged end-to-end; markers persist
- [ ] No Wrong Door deps real, not decorative
- [ ] Resolution Integrity distinguishes closure vs verified resolution
- [ ] Dispute + escalation export work; no fake government ticket
- [ ] Voice simulation clearly labelled; live voice optional
- [ ] Image path honest in keyless mode; worker completes jobs in default stack
- [ ] Auth + object-level isolation tests pass
- [ ] Playwright principal scenario passes
- [ ] BUILD_REPORT lists verified vs simulated vs deferred
- [ ] Pitch deck + demo script present
- [ ] README lets a stranger start the app

---

## 20. BUILD_REPORT.md REQUIRED SECTIONS

Executive status · Implemented architecture · Feature matrix (verified/simulated/experimental/deferred/blocked) · Runtime URLs/ports · Test commands/results · AI eval honesty · Self-critique defects fixed/remaining · Evidence links · Decisions/deviations · Deployment readiness · Exact user actions left

Never claim unrun checks as passed.

---

## 21. DEMO SCRIPT TARGET (≤3:00)

0:00 problem · 0:15 voice/text intake · 0:45 evidence+**geotag** · 1:05 No Wrong Door graph · 1:30 officer action + closure · 1:50 Resolution Integrity + dispute · 2:20 escalation + civic memory · 2:40 resilience/keyless · end

---

## 22. FINAL DIRECTIVE

Begin immediately.

1. Inspect the existing NagarSuno workspace.
2. Do not rebuild from scratch.
3. Make the platform **seamless**.
4. Fix geotags/maps/geospatial persistence and rendering completely for the principal journey.
5. Finish P0 backend↔frontend↔db↔worker seams.
6. Run it.
7. Browser-test it.
8. Critique it.
9. Improve it (bounded cycles).
10. Produce hackathon deliverables with honest evidence.

**Never confuse source code with a working feature.**  
**Never confuse simulation with live integration.**  
**Never confuse administrative closure with civic resolution.**  
**Never ship a map that cannot geotag the demo complaint.**

Proceed with implementation, verification, and self-improvement now.
