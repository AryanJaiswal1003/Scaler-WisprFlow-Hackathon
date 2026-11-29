# NagarSuno — Improvement Proposal (2026-11-29)

Source: local run (SQLite + uvicorn + Vite), live API end-to-end smoke, live browser walkthrough of the citizen journey, Playwright suite, and an adversarial API probe of the running server.

## Baseline (before changes)

| Check | Result |
|---|---|
| Backend `pytest` | 124 passed, 24 skipped (opt-in Postgres / S3 / broker suites) |
| Frontend `vitest` | 8 passed |
| Frontend `npm run build` | OK, but ~10 MB of chunks (CopilotKit pulls mermaid + shiki grammars) |
| Live API E2E (`artifacts/live_e2e_smoke.py`) | `LIVE_E2E_OK` — intake → draft → approval → case → assignment → dependency ordering (409) → response → dispute → escalation → export |
| Playwright | 18/18 failed to launch: branded Chrome is not installed and Playwright's Chromium download hung on this network (infra, not app) |
| Cross-user isolation probe | Held on ~45 read/write probes |

Legend: **P0** must fix · **P1** should fix · **P2** nice to have. Status: ✅ done in this pass · 🔜 proposed.

---

## 1. UX — citizen comprehension ("a villager must understand it")

| # | Pri | Issue | Evidence | Proposal | Status |
|---|---|---|---|---|---|
| UX-1 | P0 | Typed sentence is ignored. "Big pothole on MG Road…" → bot asks "Choose a category" and later re-asks location. | Live walkthrough | Infer category (+ description) from the first free-text message in EN/HI/KN; carry the user's words into the chat | ✅ |
| UX-2 | P0 | Selected category option becomes white-on-white; label disappears | Screenshot, `ReportPage.tsx:387` (`text-composer-action-ink` overridden by `text-white/90`) | Large icon tiles with a visible selected state | ✅ |
| UX-3 | P0 | Draft review is a developer form: raw latitude/longitude, "Uncertainty in metres", "How the point was chosen", MIME types, storage-backend disclaimers | `ReportPage.tsx:565-618` | Three plain steps: *What · Where · Photo*, a big "Use my location" button and map pin; coordinates hidden under "Advanced" | ✅ |
| UX-4 | P0 | Citizen home shows an analytics dashboard ("Scope snapshot", "No time or scope filter is exposed by this API", "Neglect indicators", an empty black graph panel) | Screenshot | Remove from citizen home; show "My complaints" cards with a 4-step progress tracker and one clear next action | ✅ |
| UX-5 | P0 | Landing page leads with a developer status panel ("Escalation export is available; official submission needs a configured destination") | Screenshot | Replace with a 3-step "How it works" (Tell · We route · Track) in plain words, big primary action | ✅ |
| UX-6 | P1 | Status shown as internal codes / 7-dimension tables (lifecycle, administrative outcome, evidence assessment…) on every card | `ui.tsx DimensionList` | One plain-language "next step" bucket per case; full detail behind "More details" | ✅ |
| UX-7 | P1 | "Civic ⌄" chip looks like a dropdown but is a static span | `Home.tsx:229`, `AccountPages.tsx:128` | Remove fake affordances | ✅ |
| UX-8 | P1 | Chat avatars are the letters "N"/"Y"; user answer echoed as raw code `pothole` | Live walkthrough | prompt-kit `Message` with avatars; map codes to localized labels | ✅ |
| UX-9 | P1 | One-row composer clips text; no visible "Send" label (icon-only) for low-literacy users | Screenshot | prompt-kit `PromptInput` auto-grow + labelled buttons ("Send", "Speak", "Photo") | ✅ |
| UX-10 | P1 | No progress indicator during intake (user doesn't know how many questions remain) | — | Step indicator: What → Where → Check → Send | ✅ |
| UX-11 | P2 | Icons absent for categories — text-only choices are hard for low literacy | — | Pictogram per category | ✅ |
| UX-12 | P2 | Audio read-aloud of questions (TTS) for non-readers | — | Web Speech API `speechSynthesis` "Listen" button on bot messages | ✅ |
| UX-13 | P2 | Notification list repeats the 7-dimension table per note | `Home.tsx:390-411` | Compact notification rows with a link | ✅ |
| UX-14 | P0 | Found by the new E2E: uploading a photo on the review screen silently discarded an unsaved map pin (draft version bump reset the form) | `villager-journey.spec.ts` | Pins save immediately; unsaved text edits are merged over server refreshes | ✅ |
| UX-15 | P1 | Found by the new E2E: phone home page scrolled sideways in Kannada (textarea `field-sizing: content` + grid `min-width:auto`) | `villager-journey.spec.ts` | `min-w-0` on composer, tabs and grid children | ✅ |
| UX-16 | P1 | Lists unbounded; abandoned chats labelled with raw backend prompts | Live data | 6 per page + "Show more"; plain "Your report" label | ✅ |
| UX-17 | P1 | Officer desk was a grid of status codes with a status `<select>` and a 7-field context dump per card | Screenshot | Buckets (Ready / In progress / Waiting / Done) with counts, tabs, one job per card with a plain next step and a big "Open this job"; details kept under "Task context" | ✅ |

## 2. UI — visual design system

| # | Pri | Issue | Proposal | Status |
|---|---|---|---|---|
| UI-1 | P1 | Flat, generic teal look; no hierarchy between "act now" and "information" | Warm dusk palette (sunset orange → mauve → deep plum) from the reference boards, grain gradient hero, glass cards, Source Serif display headings (font already bundled but unused) | ✅ |
| UI-2 | P1 | No component system; every page hand-rolls buttons/cards | shadcn-compatible setup (`components.json`, `@/` alias, `cn`) + prompt-kit and Watermelon UI registry components | ✅ |
| UI-3 | P2 | Inconsistent radii, shadows and inline hex colours (`#f6f7f9`, `#edf8f4`) | Tokens only | ✅ (citizen surfaces) |
| UI-4 | P2 | Dark mode absent | Token-driven; out of scope for this pass | 🔜 |

## 3. Backend

| # | Pri | Issue | Evidence | Status |
|---|---|---|---|---|
| BE-1 | P0 | Idempotency keys not scoped to the case — same key on case B replays case A (B is never disputed/cancelled) | Reproduced live | ✅ (agent) |
| BE-2 | P0 | AG-UI RTI agent threads not owner-scoped; user B read user A's private case packet; packet trusted from client | Reproduced live | ✅ (agent) |
| BE-3 | P1 | Async upload handlers block the event loop (0.8 s stall of `/health/live`) | Reproduced live | ✅ (agent) |
| BE-4 | P1 | Whitespace-only complaints and unknown categories accepted; NUL bytes accepted (Postgres 500) | Reproduced live | ✅ (agent) |
| BE-5 | P1 | No body size limit (20 MB JSON accepted); 422 echoes entire input (2 MB error body) | Reproduced live | ✅ (agent) |
| BE-6 | P1 | Home page fan-out: ~115 SQL queries / 17 requests for 8 cases; ~1,700 queries at the cap | Measured | ✅ `GET /cases/overview` (agent) |
| BE-7 | P1 | Free-text intake ignored (see UX-1) | Live | ✅ (agent) |
| BE-8 | P1 | IDs read before flush → `subject_id: null` on link events, `dossier_id: null` in escalation outbox | Reproduced live | ✅ (agent) |
| BE-9 | P2 | Email not validated (`"   "` → 201); int overflow → 500; three error-body shapes; naive timestamps on SQLite | Reproduced live | ✅ (agent) |
| BE-10 | P2 | Missing indexes: `citizen_cases.issue_id`, `outbox_events.published_at`, consent composite, `case_events(case_id,kind)`, `notifications.case_id` | Code | ✅ (agent) |
| BE-11 | P1 | Export GETs write audit rows/notifications on every call (prefetch/retry spam) | Reproduced live | ✅ export text/JSON/PDF are POST; GET returns 405 |
| BE-12 | P1 | Auth rate limit counted every attempt per IP, including valid session refreshes: 99 refreshes got 429 during the E2E run and logged citizens out (one carrier-NAT IP = one village) | Reproduced in E2E | ✅ valid refresh tokens never throttled; only failed logins/refreshes count; 10 failed logins per account per 15 min. 🔜 trusted-proxy config |
| BE-13 | P2 | Unbounded lists (timeline, feedback, messages); `/officer/tasks` `limit(100)` without ORDER BY | Code | ✅ timeline and decisions capped at the newest 500; officer queue ordered open-first, newest-first. Conversation messages are bounded by the intake flow itself |
| BE-14 | P2 | Refresh-token rotation has no reuse detection | Code | ✅ a rotated token presented again (after a 30 s race window) revokes the session |

## 4. Platform / DevEx

| # | Pri | Issue | Status |
|---|---|---|---|
| PL-1 | P0 | `APP_ENV` defaults to `development` → a forgotten env var ships demo login that mints **admin** tokens | ✅ fails closed: only an explicit `APP_ENV=development` enables demo login and other conveniences |
| PL-2 | P1 | Notifications never appear locally (no Celery worker) | ✅ opt-in inline outbox drain `NAGARSUNO_INLINE_OUTBOX=1` (agent) |
| PL-3 | P1 | Test reads developer DB (`test_streams_ignore_access_tokens_in_query_strings`) | ✅ (agent) |
| PL-4 | P1 | Playwright can only use its own downloaded browser or branded channels; when the download is blocked nothing runs | ✅ `NAGARSUNO_PLAYWRIGHT_EXECUTABLE` runs the suite on any installed Chromium-based browser |
| PL-5 | P1 | Bundle: CopilotKit (mermaid, shiki) and its CSS were wired into every page | ✅ RTI panel + CopilotKit CSS lazy-loaded only when the RTI agent is configured; prompt-kit markdown/shiki removed; CopilotKit dev inspector disabled on citizen pages |
| PL-6 | P2 | Python 3.14 has no wheels for some deps; README should pin 3.12 (`uv venv --python 3.12`) | ✅ `docs/LOCAL_RUN.md` |
| PL-7 | P2 | No CI workflow; no pre-commit | ✅ `.github/workflows/ci.yml`: backend tests + migration round-trip, web unit tests + build, live API smoke + Playwright on a fresh database (simulated locally; not yet run on GitHub). Pre-commit not added |

## 5. Human touch: sounding like a helpful person, not a form

Found by walking the report flow as a first-time user: the helper was a letter "N", asked for the place after the citizen had already said it, and answered "two bikes fell" with the next form question.

| # | Pri | Issue | Change | Status |
|---|---|---|---|---|
| HU-1 | P1 | Helper was a letter "N" with no name; people may think they are chatting with an officer | Named helper (Sahayak) with a face. Its first line says it is a computer program and that an officer reads the complaint | ✅ |
| HU-2 | P1 | The place was asked again even when the first sentence said "near the bus stop" | `heard_location` from the citizen's own words (en/hi/kn), offered back with one tap: "Yes, that is the place" | ✅ |
| HU-3 | P1 | "Two bikes fell" got no reaction | Injury and live-wire words (en/hi/kn) add one line: call 112 first if anyone needs help now | ✅ |
| HU-4 | P2 | No acknowledgement of how the problem affects people | One caring line per category, after "Understood, this is about…" | ✅ |
| HU-5 | P2 | Questions read like validation rules ("at least 10 characters") | Questions say thank you first and ask "what do you see, and since when?" (backend prompts and UI) | ✅ |
| HU-6 | P2 | Spinner while waiting; every bubble had its own face and Listen button | Typing dots ("Sahayak is writing…"); grouped turns with one face and one Listen for the whole turn | ✅ |
| HU-7 | P2 | Review screen was only a form | "What I understood" read-back sentence with Listen | ✅ |
| HU-8 | P2 | Sending ended silently on the complaint page | Thank-you message saying where updates will appear | ✅ |
| HU-9 | P2 | Timestamps like "11/29/2026, 8:04:21 PM" | "3 hours ago", "yesterday", "1 Sept" (Indian order) in en/hi/kn; exact time on hover | ✅ |
| HU-10 | P2 | Failures showed English server text ("Conversation changed; reload before answering") | Plain localized sentences for offline, busy, server trouble and changed-elsewhere | ✅ (report flow) |
| HU-11 | P2 | Read-aloud used the first voice for the language tag | Prefer natural/neural voices; accept `hi_IN` tags; never read Hindi in an English voice | ✅ |
| HU-12 | P2 | Officer is faceless ("an officer") | Show the officer's name and role on the complaint. Needs an officer display-name field and the officers' agreement | 🔜 |
| HU-13 | P2 | No idea how long a fix takes | "Street lights are usually fixed in about N days". Needs real service-level data; not invented | 🔜 |
| HU-14 | P2 | Updates read like system events | Rewrite notifications as sentences ("The officer marked the water pipe work done") in the citizen's language | 🔜 |
| HU-15 | P1 | People who spoke still had to read replies | Sahayak says every new turn aloud (on by default, one switch to turn it off). If the last answer was spoken, it listens again by itself | ✅ |
| HU-16 | P2 | Nobody followed up | One reminder when "Is it fixed?" is unanswered 3 days after the officer's response (`enqueue_check_reminders`, dev loop and hourly Celery task) | ✅ |

### Voice first

| # | Change | Status |
|---|---|---|
| VF-1 | Landing, home and report screens lead with one big "Tap and speak" button; typing is the fallback underneath | ✅ |
| VF-2 | No Send tap after speaking: the words are sent when the person stops talking (1.8 s pause; 10 s with no speech closes the mic). Works for browser speech and for server speech (loudness-based pause detection) | ✅ |
| VF-3 | Hands-free loop: helper speaks → listens → helper speaks, until the review screen | ✅ |
| VF-4 | A spoken or typed "yes / haan / ಹೌದು" or "no / nahi / ಇಲ್ಲ" answers "Is that the place?"; "no" is never saved as the place, and "no, near the temple" keeps the place | ✅ |
| VF-5 | The review read-back and the thank-you after sending are spoken; each update has a Listen button | ✅ |
| VF-6 | The category step can be answered by voice (the words are understood by the same keyword table); tiles stay for tapping | ✅ |
| VF-7 | Review by voice: after the spoken read-back, Sahayak asks to use the phone's location, then "Shall I send your complaint now?". A spoken yes is the explicit approval and runs the same approve-and-send path as the buttons; "no" leaves it unsent | ✅ |
| VF-8 | Phones without a Hindi or Kannada voice: Sarvam text-to-speech through the API when `SARVAM_API_KEY` is set (consent-gated); otherwise a notice explains the silence instead of reading in a wrong-language voice | ✅ (Sarvam live call not verified; no key) |
| VF-9 | Brave and other browsers without a speech service: detected at the first failure, then the big button is replaced by a plain "use Chrome or type" notice | ✅ |
| VF-10 | Updates are said in the person's language (the API now returns each notice's kind) | ✅ |

## 6. Enhancements (product)

| # | Idea | Status |
|---|---|---|
| EN-1 | Read-aloud for every bot question (UX-12) | ✅ |
| EN-2 | "Report again / same problem nearby" quick action from map | 🔜 |
| EN-3 | WhatsApp/SMS status updates (needs provider) | 🔜 |
| EN-4 | Offline draft queue (PWA) for poor connectivity | 🔜 |
| EN-5 | Ward-level public progress board | 🔜 |
| EN-6 | Kannada/Hindi native-speaker review of strings | Partly: an independent review pass fixed 94 strings (wrong meaning, grammar, Sahayak's gender, button names, register). `docs/translation-review.csv` is ready for a native speaker, which is still required |
