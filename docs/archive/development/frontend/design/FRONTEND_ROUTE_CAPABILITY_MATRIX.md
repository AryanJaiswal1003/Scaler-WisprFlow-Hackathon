# NagarSuno Frontend Route and Capability Matrix

Status: current route discovery and reconstruction evidence, 2026-11-29.

Sources inspected:

- `apps/web/src/app/router.tsx`
- `apps/web/src/app/shells.tsx`
- `apps/web/src/features/**`
- `apps/web/src/domain.ts`
- `contracts/examples/system_capabilities.json`

## Runtime Capability Contract

The current frontend consumes `GET /api/v1/system/capabilities` for:

- Intake: `en`, `hi`, `kn`; categories `drainage`, `garbage`, `other`, `pothole`, `road_damage`, `sewage`, `streetlight`, `water_leak`, `waterlogging`; location sources `user_selected`, `gps`, `geocoder`, `manual`.
- Evidence: `image/jpeg`, `image/png`, `application/pdf`, `video/mp4`, `video/quicktime`, `video/webm`; current example max size `5242880`.
- Voice: text and guided no-microphone fallback available; live voice unavailable without provider; no continuous streaming.
- Vision: keyless checks available; Gemini not configured in the example contract.
- Semantic matching: Azure text/image matching unavailable in the example contract; explicit confirmation required.
- Routing: `source_backed_rules`, Bengaluru pilot, `jurisdiction_verified: false`, `ruleset_id: bengaluru-civic-knowledge-pilot`.
- Maps: public GeoJSON and OpenFreeMap style available; geocoder false.
- RTI: Karnataka handoff and AG-UI fill agent available; direct submit false.
- External submission: unavailable unless configured; manual export remains available.
- Events: notifications plus case activity SSE available.

## Route Inventory

| Route | Shell / roles | Primary component | Backend-backed capabilities | Current redesign responsibility |
| --- | --- | --- | --- | --- |
| `/` | Public | `Landing` | Capabilities, privacy policy, demo auth, pending evidence staging, browser dictation when live voice exists | Public entry, role entry, capability honesty, inline composer and attachment controls |
| `/login` | Redirect | `Navigate` to `/` | None | Keep redirect or replace with real auth only if backend auth UI is required |
| `/register` | Redirect | `Navigate` to `/` | None | Keep redirect or replace with real auth only if backend auth UI is required |
| `/app` | Citizen/officer allowed by `CitizenShell` | `Home` | Cases, conversations, case details, feedback, consents, policy, capabilities, analytics panel, voice dictation, pending evidence | Citizen dashboard, open report resume, report history, resolution prompts, analytics summary |
| `/app/report` | Citizen/officer allowed by `CitizenShell` | `ReportStart` | Policy, consents, capabilities, conversation creation | Start text/guided report without dead mic or misleading live voice |
| `/app/report/:conversationId` | Citizen/officer allowed by `CitizenShell` | `ReportPage` | Conversation state, voice sessions, voice transcription, evidence staging/upload after draft, approval workflows, routing preview, related issues | Guided intake, inline listening, evidence, location confirmation, draft review, responsibility explanation |
| `/app/complaints/:caseId` | Citizen/officer allowed by `CitizenShell` | `CasePage desk="citizen"` | Case detail, timeline, resolution, feedback/dispute, escalation dossier/export/submit, RTI AG-UI, related evidence | Citizen tracking, proof, officer work visibility, resolution verification, escalation and RTI handoff |
| `/app/map` | Citizen/officer allowed by `CitizenShell` | `MapPage` | Cases, public GeoJSON, case details, map defaults/style | Public pinboard, private/coarse distinction, responsive map controls |
| `/app/notifications` | Citizen/officer allowed by `CitizenShell` | `Notifications` | Notifications, cases, read-state update | Notification inbox, live updates, clear case links |
| `/app/privacy` | Citizen/officer allowed by `CitizenShell` | `PrivacyPage` | Privacy policy, consent history, preferences, account deletion | Consent management, preferences, account closure clarity |
| `/app/data` | Citizen/officer allowed by `CitizenShell` | `DataPage` | Data export index/pages, evidence content, assessment rendering | Citizen data access, paginated export, sensitive data clarity |
| `/app/memory` | Citizen/officer allowed by `CitizenShell` | `MemoryPage` | Optional memory records, policy memory keys, delete optional memory | Preference/memory control with clear retention boundaries |
| `/officer` | Officer/admin `OfficerShell` | `OfficerHome` | Officer tasks, assigned case details, analytics | Officer task board, status filters, responsibility queue |
| `/officer/notifications` | Officer/admin `OfficerShell` | `Notifications caseBase="/officer/cases"` | Notifications, cases, read-state update | Officer notification inbox |
| `/officer/cases/:caseId` | Officer/admin `OfficerShell` | `CasePage desk="officer"` | Case detail, task assignment/admin directory, acknowledge/reopen/complete, agency correction, work evidence, official response | Department work execution, dependency visibility, evidence-backed response |
| `*` | Public | `Missing` | None | Simple accessible 404 |

## User-Facing Capability Modules

| Module | Implemented screens | Backend evidence | Redesign notes |
| --- | --- | --- | --- |
| Public onboarding | `/` | Capabilities, policy, demo sessions | Needs polished information hierarchy and no false provider claims |
| Complaint intake | `/app/report`, `/app/report/:conversationId` | Conversations, messages, revisions, approvals | Needs voice state inline, not unexpected navigation; current flow must remain revision-safe |
| Evidence | Landing, home, report draft, case detail, officer task photo | Evidence media types, upload endpoints, private content URLs, assessments | Needs clearer file affordances and consent-driven upload states |
| Location | Draft panel, case map point, map page | Location sources, coordinates, map defaults | Needs low-literacy route: GPS, map picker, manual fallback, uncertainty explanation |
| Responsibility/routing | Draft panel, case detail, dependency view | Source-backed routing snapshots and dependencies | Must show source-backed status, official channels, uncertainty, manual review |
| Tracking | Home, case detail, timeline, notifications | Cases, tasks, events, dimensions, SSE | Needs clean progress model and not too many nested cards |
| Officer work | `/officer`, `/officer/cases/:caseId` | Tasks, assignment, actions, evidence, official response | Needs board/table clarity and no inert filters |
| Resolution verification | Citizen case detail | Resolution assessment, checks, feedback/dispute | Needs citizen-understandable proof and next action |
| Escalation | Citizen case detail | Dossiers, source manifests, exports, configured submission | Must distinguish export, approved draft, external submit unavailable/refused/sent |
| RTI handoff | Citizen case detail | RTI packet and AG-UI form fill | Must state NagarSuno does not file on government portal |
| Privacy/data/memory | `/app/privacy`, `/app/data`, `/app/memory` | Consents, preferences, exports, optional memory | Needs trustworthy, low-jargon control UI |
| Analytics | Home, officer, map | Role-scoped analytics endpoints | Must avoid fabricated metrics and show limitations |

## Immediate Inventory Findings

- There is no separate admin shell route; admin uses officer routes with extra directory/assignment controls.
- Public auth is demo-session based in development; `/login` and `/register` redirect to `/`.
- Diagnostics UI is not currently present in the frontend router.
- The current route set is already code-split with `lazy` route imports.
- Live voice is capability-gated; inline dictation exists on landing/home when the provider is configured, while unavailable live speech is labelled as guided report fallback. The opt-in Deepgram browser specs remain skipped in default runs unless live credentials are present.
- The frontend must keep public map privacy distinction: exact owned points versus coarse public reports.

## Current Browser Coverage Evidence

- `e2e/responsive-routes.spec.ts` covers public, citizen and officer route surfaces at 360x844, 390x844, 1024x768, 1280x800 and 1440x900 for horizontal overflow.
- `e2e/composer-accessibility.spec.ts` covers public/home/report composers, attachment affordances, mobile composer controls and Hindi intake.
- `e2e/principal-journey.spec.ts` covers citizen intake, draft review disclosures, evidence upload, manual map coordinates, approval, complaint submission and map listing.
- `e2e/privacy-data.spec.ts` covers privacy, data export and optional memory routes on mobile.
- `e2e/analytics-overview.spec.ts` covers citizen/officer analytics and the officer active-task overflow disclosure.
- `e2e/officer-responsibility.spec.ts`, `resolution-escalation.spec.ts`, `rti-agent-handoff.spec.ts` and `related-issue-link.spec.ts` cover officer task execution, citizen dispute/escalation, RTI handoff and explicit related-report linking.
