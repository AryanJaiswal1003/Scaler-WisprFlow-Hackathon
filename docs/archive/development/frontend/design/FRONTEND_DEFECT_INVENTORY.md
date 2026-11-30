# NagarSuno Frontend Defect Inventory

Status: live audit in progress. The public ngrok URL is currently offline, so the latest continuation records the ngrok blocker plus defects reproduced in a real browser against the local running frontend at `http://127.0.0.1:5173/`.

## P0 / P1 Defects

### FE-001: Public microphone button navigates to a simulated report instead of starting inline listening

- Current status: fixed in current working tree. Browser re-test confirmed the public mic stays on `/` and shows inline `Live speech is not available.`
- Affected route: `/`
- Reproduction:
  1. Open the public landing page while signed out.
  2. Press the microphone control in the public composer.
  3. Observe automatic demo citizen sign-in and navigation to `/app/report?mode=simulation&start=voice`.
- Actual behavior: the control is labelled as the microphone/guided voice action but moves the user into a different page and explicitly states `Voice simulation. No microphone audio is recorded or transcribed.`
- Intended behavior: if browser recording and a real provider are available, start inline dictation in the same composer. If not available, show a clear inline unavailable/simulation choice before navigation.
- Likely root cause: `Landing.useMic()` routes unauthenticated or unavailable-live-voice users through `startCitizen("/app/report?mode=simulation&start=voice")`.
- Evidence: `nagarsuno-audit-report-simulation-after-mic.png`.

### FE-002: Public capability copy contradicts source-backed routing work

- Current status: fixed in current working tree. Browser re-test showed the updated source-backed, officer-review-limited prototype copy.
- Affected route: `/`
- Reproduction:
  1. Open the public landing page.
  2. Read footer/capability text.
- Actual behavior: page states `Department names are simulated` while also showing routing capability copy and backend now exposes source-backed civic routing metadata.
- Intended behavior: copy should distinguish source-backed responsibility candidates from unverified exact jurisdiction and official submission limitations.
- Likely root cause: stale translation copy from earlier prototype stage.
- Evidence: landing snapshot text from browser audit.

### FE-003: Citizen home overwhelms the first screen with navigation and demo volume

- Current status: fixed in current working tree for the frontend surface. The black composer has been replaced with the civic token palette, mobile nav no longer wraps into multiple rows, long history lists are behind explicit expandable sections, and the complaint history now renders a bounded preview before a secondary `More complaints` disclosure. Demo account data can still accumulate during local testing, but it no longer forces every complaint card into the opened primary history view.
- Affected route: `/app`
- Reproduction:
  1. Press public microphone button or `Enter as a citizen`.
  2. Navigate to `/app`.
  3. Inspect first viewport on mobile.
- Actual behavior: shell pills wrapped across multiple rows, then a large black composer card appeared. Below the fold there were 100 complaints, many repeated drafts, and mixed-language validation strings such as Hindi error copy in the English interface.
- Intended behavior: citizen home should show a clear primary action, a small number of next required actions, and progressive access to history/search.
- Likely root cause: demo seed volume is rendered directly without prioritization, grouping, search, or deduplication; shell navigation is not responsive enough for mobile.
- Evidence: `nagarsuno-audit-citizen-home.png`.

### FE-004: Map route hides the map below summary content on mobile

- Current status: fixed in current working tree. The map canvas is ordered before the summary/layer panel on small screens.
- Affected route: `/app/map`
- Reproduction:
  1. Enter as citizen.
  2. Navigate to `/app/map` at 390px width.
- Actual behavior: first viewport shows nav and a large summary card; the actual map is not visible without scrolling.
- Intended behavior: map route should prioritize the map canvas and compact layer controls on small screens, with summary counts secondary.
- Likely root cause: desktop-first card composition before the map canvas.
- Evidence: `nagarsuno-audit-map-mobile.png`.

### FE-005: Privacy consent history repeats identical rows

- Current status: fixed in current working tree. Browser re-test showed identical consent rows compacted with record counts.
- Affected route: `/app/privacy`
- Reproduction:
  1. Enter as the demo citizen.
  2. Open `/app/privacy`.
  3. Inspect the consent history after the purpose controls.
- Actual behavior: identical RTI consent rows repeat many times, pushing useful privacy controls down the page.
- Intended behavior: the page should summarize repeated consent records or provide a compact chronological history without flooding the primary privacy view.
- Likely root cause: every consent record is rendered directly with no grouping or compaction.
- Evidence: live browser text audit showed repeated `Open the official RTI website with prepared wording: Allowed · v1` entries.

### FE-006: Data export exposes raw technical section names

- Current status: fixed in current working tree for observed section names. Browser re-test showed readable labels; `voice_turns` was subsequently added after the re-test exposed it.
- Affected route: `/app/data`
- Reproduction:
  1. Enter as the demo citizen.
  2. Open `/app/data`.
  3. Read the export section list.
- Actual behavior: citizen-facing export mixes readable labels with raw names such as `auth_sessions`, `case_operations`, `conversation_turns`, `stored_objects`, `issue_links`, and `account_deletions`.
- Intended behavior: all visible section names should be citizen-readable while preserving exact field names inside advanced record details if needed.
- Likely root cause: missing label coverage in export section translation/mapping.
- Evidence: live browser text audit of `/app/data`.

### FE-007: Officer desk renders analytics and 100 task cards before focused work triage

- Current status: partially fixed in current working tree. Browser re-test showed the desk now prioritizes active tasks (`21 / 100`) and moves analytics below the work queue. Stored demo task agency names still include legacy `simulated` labels.
- Affected route: `/officer`
- Reproduction:
  1. Enter as demo officer.
  2. Open `/officer`.
  3. Inspect first page content.
- Actual behavior: analytics blocks precede the task queue, the queue reports `100 / 100`, and completed/ready tasks appear as large repeated cards with legacy labels like `Water department (simulated)` and `Road department (simulated)`.
- Intended behavior: officer desk should prioritize actionable assigned work, dependency/blocked state, evidence needs, and source-backed department labels. Analytics should be secondary.
- Likely root cause: officer screen renders the entire task query directly and stored demo records still contain old simulated agency names.
- Evidence: live browser text audit of `/officer`.

### FE-008: Officer case workspace showed disabled task controls for completed work

- Current status: fixed in current working tree. Browser re-test showed the completed water task no longer displays disabled `Record what was done` / `This task is complete` buttons; it shows the relevant reopen and evidence actions.
- Affected route: `/officer/cases/:caseId`
- Reproduction:
  1. Enter as demo officer.
  2. Open an officer case with one completed task and one ready task.
  3. Inspect the `Record what was done` section.
- Actual behavior: completed tasks still rendered record/complete buttons, but disabled, making them look like broken controls.
- Intended behavior: only actions that can currently run should be visible; completed tasks should show reopen/evidence context.
- Likely root cause: task action buttons were always rendered and disabled by status instead of conditionally rendered by task state.
- Evidence: live browser text audit before and after the `CasePage` change.

### FE-009: Published ngrok endpoint is offline

- Current status: open release blocker outside the code changes in this pass.
- Affected route: `https://john-cathedral-sprig.ngrok-free.dev/`
- Reproduction:
  1. Open the published ngrok URL in a real browser.
  2. Observe the ngrok error page.
- Actual behavior: browser shows `ERR_NGROK_3200 - The endpoint john-cathedral-sprig.ngrok-free.dev is offline.`
- Intended behavior: the public preview URL should serve the current NagarSuno frontend and backend for manual stakeholder testing.
- Likely root cause: ngrok tunnel/process is stopped or the public URL has expired.
- Evidence: browser audit snapshot from this continuation.

### FE-010: Public landing composer was below the first viewport on small screens

- Current status: fixed in current working tree. The public composer is now visible before the capability card at 390px and 360px, and remains visible in the first desktop viewport.
- Affected route: `/`
- Reproduction:
  1. Open the public landing page locally.
  2. Inspect the first desktop and mobile viewports.
- Actual behavior: the first viewport emphasized the brand and capability card while the report composer was pushed below the fold, especially at 390px and 360px widths.
- Intended behavior: the primary citizen reporting control must be visible immediately.
- Likely root cause: oversized hero spacing plus mobile DOM order that placed the capability card before the composer.
- Evidence: `nagarsuno-baseline-public-landing-1440.png`, `nagarsuno-public-landing-390x844.png`, fixed screenshots `nagarsuno-public-landing-1440x900-after.png`, `nagarsuno-public-landing-390x844-after-order.png`, `nagarsuno-public-landing-360x844-final.png`.

### FE-011: Citizen home rendered closed history panels into the initial accessibility tree

- Current status: fixed in current working tree. Initial citizen home accessibility snapshot dropped from 2368 refs to 56 refs by lazy-rendering heavy disclosure contents only after expansion.
- Affected route: `/app`
- Reproduction:
  1. Sign in as the demo citizen.
  2. Open `/app`.
  3. Capture the accessibility snapshot while `Continue a report`, `Your complaints`, and `Conversations` are closed.
- Actual behavior: the page still rendered large case and conversation lists into the initial DOM/accessibility tree, creating noisy navigation and unnecessary work.
- Intended behavior: closed disclosure panels should not flood the initial tree; history should render when the user asks for it.
- Likely root cause: `<details>` hid the content visually but all mapped records were still rendered unconditionally.
- Evidence: browser snapshot count before and after the lazy-render change.

### FE-012: Mobile signed-in navigation clipped notification route

- Current status: fixed in current working tree. At 360px, the signed-in navigation wraps to show `Report an issue`, `Home`, `Map`, and `Notifications (1)` with no horizontal overflow.
- Affected routes: `/app`, `/officer`
- Reproduction:
  1. Sign in as demo citizen.
  2. Set viewport to 360px.
  3. Inspect the top navigation.
- Actual behavior: the app shell used hidden horizontal overflow, so `Notifications (1)` was clipped and discoverability depended on unnoticed horizontal scrolling.
- Intended behavior: core routes should be visible on small screens without hidden clipped navigation.
- Likely root cause: `AppFrame` used `overflow-x-auto` and `shrink-0` route chips on mobile.
- Evidence: `nagarsuno-citizen-home-360x844-final.png`, fixed screenshot `nagarsuno-citizen-home-360x844-after-nav.png`.

### FE-013: Notification feed dumped full case context into every card

- Current status: fixed in current working tree. Case dimensions, decisions, responsibility routing, coordinates and open-task details now live behind an explicit `Case context` disclosure and are lazy-rendered only when expanded.
- Affected route: `/app/notifications`, `/officer/notifications`
- Reproduction:
  1. Sign in as demo citizen.
  2. Open `/app/notifications`.
  3. Inspect the notification list at mobile width.
- Actual behavior: each notification rendered full case lifecycle, decision, routing and task details directly in the feed, making the page read like a case detail page rather than an inbox.
- Intended behavior: notifications should be concise status notices with case links and optional detail expansion.
- Likely root cause: `Notifications` always rendered `DimensionList`, `DecisionLine`, `ResponsibilityList`, coordinates and open-task details inline.
- Evidence: fixed screenshot `nagarsuno-notifications-360x844-after-context-disclosure.png`; accessibility snapshot shows 29 refs with two `Case context` disclosure controls.

### FE-014: Map route rendered the full report index under the map on initial load

- Current status: fixed in current working tree for the report index. The backing report list is now behind an explicit expandable section and lazy-renders only when opened. The map still exposes many marker buttons because mapped points remain keyboard-accessible; clustering or marker virtualization remains a later map refinement.
- Affected route: `/app/map`
- Reproduction:
  1. Sign in as demo citizen.
  2. Open `/app/map` at 360px width.
  3. Capture the accessibility snapshot.
- Actual behavior: the route rendered the map plus every report card with lifecycle, decisions and routing details, creating a 1891-ref initial accessibility snapshot.
- Intended behavior: the map should open as a map workspace first, with the report index available on demand.
- Likely root cause: the `MapPage` report list rendered all cases unconditionally below the map.
- Evidence: `nagarsuno-map-360x844-before.png`, fixed screenshot `nagarsuno-map-360x844-after-list-disclosure.png`; interactive ref count before the list fix was 238 and initial DOM query after the fix showed 20 interactive controls outside the map marker layer.

### FE-015: Officer desk rendered full task context into every active card

- Current status: fixed in current working tree. Each task now shows the status, action, description and issue summary first, with routing, agency, coordinates, verification and dependency context behind a localized `Task context` disclosure that lazy-renders only when opened.
- Affected route: `/officer`
- Reproduction:
  1. Sign in as demo officer.
  2. Open `/officer` at 360px width.
  3. Capture the accessibility snapshot before opening any task detail.
- Actual behavior: all active task cards rendered full routing, coordinates, citizen decision, evidence state and dependency text into the initial tree; the 360px snapshot reported 1073 refs.
- Intended behavior: the officer desk should support fast triage first, then reveal detailed task context only when the officer asks for it.
- Likely root cause: `OfficerHome.taskCard()` rendered every detail field unconditionally for all active tasks.
- Evidence: `nagarsuno-officer-desk-360x844-before.png`, `nagarsuno-officer-desk-360x844-after-context-disclosures.png`; compact snapshot total refs dropped from 1073 to 439.

### FE-016: Officer case workspace horizontally overflowed on mobile

- Current status: fixed in current working tree. Shared surfaces, fields and form controls now shrink inside grid layouts, long case headings wrap, and card-level horizontal overflow is clipped so the page no longer scrolls sideways.
- Affected route: `/officer/cases/:caseId`
- Reproduction:
  1. Sign in as demo officer.
  2. Open a case from `/officer` at 360px width.
  3. Compare `documentElement.scrollWidth` and `clientWidth`.
- Actual behavior: the shared case page exceeded the viewport (`scrollWidth` 394 before the fix), mostly around card/grid content and long action workspace rows.
- Intended behavior: officer case pages must remain usable at 360px with no horizontal scroll while preserving backend-backed map, evidence, task action and response controls.
- Likely root cause: grid children and form controls did not consistently use `min-width: 0`; shared surfaces allowed internal content to create page-level horizontal overflow.
- Evidence: `nagarsuno-officer-case-360x844-before-overflow-fix.png`, `nagarsuno-officer-case-360x844-after-overflow-fix.png`; browser measurement after the fix reported `clientWidth=360` and `scrollWidth=360`.

### FE-017: Citizen case pages buried evidence, RTI and escalation under repeated context and audit history

- Current status: fixed in current working tree for the initial case page load. Nearby report candidates, responsibility routing, task dependency context, resolution history, and timeline events now lazy-render behind explicit disclosures: `Nearby reports`, `Who may need to act`, `What has to happen first`, `Earlier checks`, and `What has happened`.
- Affected route: `/app/complaints/:caseId`
- Reproduction:
  1. Sign in as demo citizen.
  2. Open an escalation-drafted case at 360px width.
  3. Inspect the top of the case page before expanding optional context.
- Actual behavior: 50 nearby-report candidates and their statement textareas/buttons rendered immediately before evidence, resolution, RTI and escalation sections; resolution history and timeline events were also rendered into the initial accessibility tree.
- Intended behavior: the case should lead with status, location, evidence, resolution and next actions, while optional source/context lists remain available on demand.
- Likely root cause: `NearbyReports`, `ResponsibilityList`, `RuleTrace`, `DependencyView`, resolution history, and timeline sections rendered full context inline on shared case pages.
- Evidence: browser measurement after the fix reported no horizontal overflow and closed disclosure summaries for `Nearby reports (50)`, `Who may need to act`, `What has to happen first (2)`, `Earlier checks (2)`, and `What has happened (12)`.

### FE-018: RTI form was blocked by Copilot Runtime availability even though backend packet data existed

- Current status: fixed in current working tree. The frontend now fills RTI fields from the backend-generated case packet when Copilot Runtime is unavailable, while still allowing the agent path when it is ready. Copy distinguishes the fallback path from agent fill and keeps the portal handoff honest.
- Affected route: `/app/complaints/:caseId`
- Reproduction:
  1. Open a disputed citizen case while Copilot Runtime is unavailable.
  2. Inspect the RTI panel.
- Actual behavior: the RTI fill button was disabled and the expected form fields never appeared, leaving a dead-looking action even though the backend could build the RTI application text.
- Intended behavior: citizens should receive an editable RTI draft from stored case records without invented filing status; agent assistance is optional and must not block the backend-backed packet path.
- Likely root cause: `RtiAgentPanel` gated filling on `useAgent().isReady`; `/api/v1/cases/{case_id}/rti/packet` returned source data but did not include the already available `build_rti_form` output.
- Evidence: `tests/test_rti.py` passed after extending the packet response, and `npm run test:e2e -- e2e/rti-agent-handoff.spec.ts` passed with Copilot Runtime unavailable.

### FE-019: Report intake composer exposed a vague voice action when live speech was unavailable

- Current status: fixed in current working tree. The empty report answer composer now labels the fallback action as `Start guided report` when live speech is unavailable, instead of the generic `Start`.
- Affected route: `/app/report/:conversationId`
- Reproduction:
  1. Sign in as a citizen.
  2. Start a text report at `/app/report`.
  3. Proceed to a free-text prompt while no live speech provider is configured.
- Actual behavior: the page honestly said live speech was unavailable, but the empty composer still exposed a microphone icon whose accessible name was only `Start`.
- Intended behavior: unavailable live speech must not be presented as a live mic action; fallback controls should be explicit about guided report behavior.
- Likely root cause: `ReportPage.composerVoiceLabel()` fell back to the old `startHere` label whenever live voice was unavailable.
- Evidence: live browser control audit after the fix showed the button labelled `Start guided report`; `npm run test:e2e -- e2e/composer-accessibility.spec.ts` passed 5 tests after updating the stale assertion.

### FE-020: Privacy consent actions created a mobile control wall

- Current status: fixed in current working tree. Consent action rows are now behind a localized `Consent choices` disclosure and lazy-render only when expanded, while grouped consent history remains visible.
- Affected route: `/app/privacy`
- Reproduction:
  1. Sign in as demo citizen.
  2. Open `/app/privacy` at 360px width.
  3. Inspect the consent section before preferences.
- Actual behavior: every policy purpose rendered paired `Allow` and `Withdraw` buttons at once, creating a long mobile control wall before the citizen reached preferences and account closure context.
- Intended behavior: current consent history should remain visible, with detailed purpose-by-purpose actions available on demand.
- Likely root cause: `PrivacyPage` mapped every policy purpose directly in the primary consent history card.
- Evidence: browser measurement after the fix reported no horizontal overflow, refs reduced from 39 to 18, and closed summaries for `Account (1)` and `Consent choices (11)`; `npm run test:e2e -- e2e/privacy-data.spec.ts` passed.

### FE-021: Officer desk still rendered too many active task cards before analytics

- Current status: fixed in current working tree. The desk now renders the first active task set before analytics and places the remaining active tasks behind a localized `More active tasks` disclosure that lazy-renders only when expanded.
- Affected route: `/officer`
- Reproduction:
  1. Sign in as demo officer.
  2. Open `/officer` at tablet width.
  3. Inspect the page before the analytics panel.
- Actual behavior: 21 active task cards rendered before the analytics overview, even after each card's deeper context was collapsed, keeping the route dense and pushing overview information far down the page.
- Intended behavior: officers should see an immediately actionable triage preview, then expand more work when needed, while the analytics panel remains reachable without scrolling past the entire active backlog.
- Likely root cause: `OfficerHome` mapped all active tasks directly before `AnalyticsPanel`.
- Evidence: browser measurement after the fix showed no horizontal overflow and a closed `More active tasks (12)` disclosure; `npm run test:e2e -- e2e/analytics-overview.spec.ts` passed with an assertion for the disclosure.

### FE-022: Draft review rendered secondary routing and related-report context inline before approval

- Current status: fixed in current working tree. Nearby report matching and responsibility/task-order routing are now closed disclosures that lazy-render when opened, keeping the draft review focused on category, location, evidence, and approval.
- Affected route: `/app/report/:conversationId`
- Reproduction:
  1. Sign in as demo citizen.
  2. Complete category, description, and location intake until the complaint draft appears.
  3. Inspect the draft review at 360px width.
- Actual behavior: the page rendered nearby-report notes, unavailable semantic provider reasons, full responsibility routing, rule trace, candidate agencies, source limitations, and task dependency detail inline before the approval action.
- Intended behavior: source-backed context must remain available, but the primary draft review should lead with citizen-editable fields, map point, evidence, and approval/submission state.
- Likely root cause: `RelatedIssues` and `RoutingBlock` rendered all secondary context unconditionally inside `DraftPanel`.
- Evidence: browser measurement after the fix showed no horizontal overflow and closed `Nearby reports` and `Who may need to act` summaries; `npm run test:e2e -- e2e/principal-journey.spec.ts` passed with assertions that the disclosure content is lazy-rendered.

### FE-023: Map markers flooded the keyboard focus order

- Current status: fixed in current working tree. Visual MapLibre markers are no longer keyboard-focusable DOM buttons; the existing `Reports behind this map` records list remains the keyboard-accessible route to every mapped complaint.
- Affected route: `/app/map`
- Reproduction:
  1. Sign in as demo citizen.
  2. Open `/app/map` at 360px width with the seeded report set.
  3. Count focusable marker elements and total interactive refs.
- Actual behavior: the initial map rendered 131 focusable marker buttons before the user opened the report records list, raising the initial interactive ref count to 152.
- Intended behavior: the visual map can preserve mouse popups, but keyboard users should not tab through every rendered marker when the route already provides an accessible records list.
- Likely root cause: `CivicMap` assigned `role="button"`, `tabIndex=0`, and keyboard handlers to every marker.
- Evidence: browser measurement after the fix reported `markerButtons=0`, `hiddenMarkers=131`, no horizontal overflow, and initial refs reduced to 21; `npm run test:e2e -- e2e/principal-journey.spec.ts` and full `npm run test:e2e` passed.

### FE-024: Citizen home overflowed in desktop-style 360px viewport

- Current status: fixed in current working tree. The global box-sizing reset is explicit, and citizen home hero/stat/disclosure wrappers are constrained with `min-w-0`, `max-w-full`, and overflow clipping where appropriate.
- Affected route: `/app`
- Reproduction:
  1. Sign in as demo citizen.
  2. Set a 360x844 Playwright viewport.
  3. Open `/app` and compare `documentElement.scrollWidth` to `clientWidth`.
- Actual behavior: the citizen home overflowed by 5px in the Playwright desktop-style 360px viewport. Browser diagnostics showed full-width hero/stat/detail cards extending past the padded main content box.
- Intended behavior: required mobile widths should have no horizontal scroll across public, citizen, and officer routes.
- Likely root cause: the app did not explicitly enforce the standard `border-box` reset, and several citizen home grid/detail wrappers did not bound their width inside padded containers.
- Evidence: `apps/web/e2e/responsive-routes.spec.ts` now covers public, citizen, and officer routes at 360x844, 390x844, 1024x768, 1280x800, and 1440x900; focused responsive spec passed, and full `npm run test:e2e` passed 15 tests with 2 opt-in Deepgram live-voice tests skipped.

### FE-025: Analytics overview exposed a disabled prototype slider

- Current status: fixed in current working tree. The analytics panel now renders a static `Scope snapshot` with role, visibility and case count from `/api/v1/analytics/overview`; there is no disabled `Scope` slider or prototype-preview copy.
- Affected routes: `/app`, `/officer`
- Reproduction:
  1. Sign in as a citizen or officer.
  2. Open the home/desk analytics overview.
  3. Inspect the `Scope` card.
- Actual behavior: the card rendered a disabled range input labelled `Scope` with copy saying the control was a prototype preview until the API exposed filters.
- Intended behavior: controls that cannot change backend data should not be exposed as controls. The UI should honestly show the current backend scope and say no time/scope filter is available.
- Likely root cause: `AnalyticsPanel` kept a visual range-control placeholder after analytics moved to live backend read models.
- Evidence: `apps/web/e2e/analytics-overview.spec.ts` asserts `Scope snapshot`, the no-filter copy, and no `Scope` slider.

### FE-026: Public landing footer still called the app a local prototype

- Current status: fixed in current working tree. The footer keeps the honest limitations about cited civic sources, required location/officer review, and no government submission, but no longer labels the service as a local prototype.
- Affected route: `/`
- Reproduction:
  1. Open the public landing page.
  2. Read the footer limitation copy.
- Actual behavior: the footer began with `This is a local prototype`, which undercut the outside-facing civic platform presentation even though the rest of the limitation text was useful.
- Intended behavior: the footer should state operational limitations without framing the service as throwaway or fake.
- Likely root cause: stale early-stage landing copy in locale files.
- Evidence: `apps/web/e2e/composer-accessibility.spec.ts` asserts that `local prototype` is absent and the no-government-submission limitation remains visible.

### FE-027: RTI fallback copy exposed internal runtime jargon

- Current status: fixed in current working tree. The RTI panel now says the live RTI assistant is unavailable and that NagarSuno will fill the form from stored case records; it no longer tells citizens to start Copilot Runtime.
- Affected route: `/app/complaints/:caseId`
- Reproduction:
  1. Open a disputed citizen case while the live RTI assistant is unavailable.
  2. Read the RTI fallback text before filling the form.
- Actual behavior: the page said `RTI agent runtime is unavailable` and the error copy told citizens to start `Copilot Runtime`, which is internal implementation language.
- Intended behavior: citizens should see a plain-language fallback that explains what still works and avoids asking them to operate backend/runtime infrastructure.
- Likely root cause: integration-layer error wording leaked into user-facing copy.
- Evidence: `apps/web/e2e/rti-agent-handoff.spec.ts` asserts the live-assistant fallback text and no visible `Runtime` string.

### FE-028: Unavailable live-speech actions still used a microphone glyph

- Current status: fixed in current working tree. Public, citizen-home, report-start, and in-report composer controls now render a microphone glyph only for live voice or active recording states. Guided/unavailable fallback actions use a forward guided-report glyph.
- Affected routes: `/`, `/app`, `/app/report`, `/app/report/:conversationId`
- Reproduction:
  1. Run the app without a live speech provider.
  2. Inspect the public landing composer, signed-in home composer, and report prompt composer.
- Actual behavior: controls labelled `Live speech is not available` or `Start guided report` still displayed a microphone icon, making them look like live microphone controls.
- Intended behavior: the visual affordance should match the real capability: microphone only when live speech can run, guided-report icon when the fallback opens the guided intake.
- Likely root cause: each composer embedded the same microphone SVG regardless of provider capability.
- Evidence: `apps/web/e2e/composer-accessibility.spec.ts` asserts the guided icon on unavailable-live-speech paths.

### FE-029: Guided report prompt exposed demo sample-line controls

- Current status: fixed in current working tree. The report conversation no longer fetches `/api/v1/voice/demo-scenarios`, renders sample transcript text, or shows `Send this sample line` buttons in the citizen-facing intake composer.
- Affected route: `/app/report/:conversationId`
- Reproduction:
  1. Start a guided report while live speech is unavailable.
  2. Inspect the answer composer before typing.
- Actual behavior: the composer could show demo sample turns and a button to submit the sample line, which made the citizen flow look scripted or fake.
- Intended behavior: citizens should type, attach evidence, or use real configured live voice. Demo transcript helpers should not appear in the normal frontend intake.
- Likely root cause: the old simulated voice demo path shared UI with the citizen guided report path.
- Evidence: `apps/web/e2e/composer-accessibility.spec.ts` asserts no sample-line button is visible in the report composer.

### FE-030: Guided report fallback still used "voice simulation" copy

- Current status: fixed in current working tree. The fallback now says `Guided report mode. No microphone audio is recorded or transcribed.` and the end action says guided report voice mode, preserving the no-audio limitation without demo/simulation framing.
- Affected routes: `/app/report`, `/app/report/:conversationId`
- Reproduction:
  1. Open guided report mode while live speech is unavailable.
  2. Read the notice above the intake controls.
- Actual behavior: the notice said `Voice simulation`, which was honest but made the normal fallback path sound fake/demo-only.
- Intended behavior: the fallback should be framed as guided report intake while still making clear that microphone audio is not recorded or transcribed.
- Likely root cause: old backend mode naming leaked directly into citizen-facing copy.
- Evidence: `apps/web/e2e/composer-accessibility.spec.ts` asserts the guided-report wording and absence of visible `Voice simulation`.

### FE-031: Quick-entry failure copy still said "Demonstration entry"

- Current status: fixed in current working tree. The fallback error now says `Quick entry is unavailable in this environment.` in English, with matching Hindi and Kannada copy.
- Affected routes: `/`
- Reproduction:
  1. Trigger the unauthenticated quick-entry action in an environment where the backend demo-auth endpoint is unavailable or fails before returning a structured API error.
  2. Read the visible error below the landing composer.
- Actual behavior: fallback copy said `Demonstration entry is available only in development.`
- Intended behavior: citizen-facing error text should describe the unavailable entry path without development/prototype framing.
- Likely root cause: old demo-entry setup copy survived after the landing page was made deployment-ready.
- Evidence: `apps/web/e2e/composer-accessibility.spec.ts` asserts the public landing page does not render `Demonstration entry`.

## Baseline Screenshots Captured

- `nagarsuno-baseline-1440x900.png`
- `nagarsuno-baseline-1280x800.png`
- `nagarsuno-baseline-1024x768.png`
- `nagarsuno-baseline-390x844.png`
- `nagarsuno-baseline-360x844.png`
- `nagarsuno-audit-report-simulation-after-mic.png`
- `nagarsuno-audit-citizen-home.png`
- `nagarsuno-audit-map-mobile.png`
- `nagarsuno-baseline-public-landing-1440.png`
- `nagarsuno-public-landing-1440x900-after.png`
- `nagarsuno-citizen-home-1440x900.png`
- `nagarsuno-public-landing-390x844.png`
- `nagarsuno-public-landing-390x844-after-order.png`
- `nagarsuno-public-landing-360x844.png`
- `nagarsuno-public-landing-360x844-final.png`
- `nagarsuno-citizen-home-360x844-final.png`
- `nagarsuno-citizen-home-360x844-after-nav.png`
- `nagarsuno-notifications-360x844-after-context-disclosure.png`
- `nagarsuno-map-360x844-before.png`
- `nagarsuno-map-360x844-after-list-disclosure.png`
- `nagarsuno-officer-desk-360x844-before.png`
- `nagarsuno-officer-desk-360x844-after-context-disclosures.png`
- `nagarsuno-officer-case-360x844-before-overflow-fix.png`
- `nagarsuno-officer-case-360x844-after-overflow-fix.png`
- `nagarsuno-citizen-case-360x844-before-nearby-disclosure.png`
- `nagarsuno-citizen-case-360x844-after-context-disclosures.png`

## Remaining Verification Gaps

- The published ngrok URL is still recorded as offline in FE-009; local browser verification is current, but public preview hosting must be restored and retested before external stakeholder review.
- Default browser regression skips the two opt-in Deepgram live-voice specs unless real live-voice credentials and the required browser channel/fake audio fixture are configured.
- Real Azure text/image embedding provider calls, Gemini provider calls, official external submission destination calls, production object storage, broker/worker delivery, Docker/Compose and hosted deployment remain outside the verified frontend browser suite in this environment.
- The responsive browser suite now covers the main public, citizen and officer route surfaces across required viewports. Case-specific deep routes are covered by focused flow specs rather than every viewport permutation.
