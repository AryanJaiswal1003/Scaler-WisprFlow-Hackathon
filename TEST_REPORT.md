# NagarSuno Test Report

Status: initial hardening report. This file distinguishes deterministic offline tests, mocked integration tests, guarded live tests and browser tests. It does not claim production readiness.

Last updated: 2026-11-29

## Latest Executed Checks

| Check | Command | Result | Scope proven | Not proven |
| --- | --- | --- | --- | --- |
| Full default backend suite | `cd backend; .\.venv\Scripts\python.exe -m pytest -q --tb=short` | Latest: `129 passed, 19 skipped, 17 warnings` in 169.02s | Deterministic backend behavior, SQLite default path, mocked provider contracts, auth/session/core workflow regressions and file-backed local principal restart persistence after hardening changes. | Docker, PostgreSQL/PostGIS, live S3, Redis/Celery worker, live Wispr Flow, live Gemini, live external submission. |
| Voice and contract focused suite | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_voice_simulation.py tests/test_contracts.py -q --tb=short` | `12 passed, 17 warnings` in 21.50s | Simulated voice, Deepgram/Wispr adapter contracts with mocked HTTP/provider calls, OpenAPI/capability contract shape. | Live microphone capture, live Deepgram/Wispr service behavior, WebSocket streaming. |
| SQLite restart persistence focused suite | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_persistence_restart.py tests/test_contracts.py -q --tb=short` | Latest: `4 passed, 17 warnings` in 10.53s | File-backed SQLite application records persisted across TestClient/SQLAlchemy engine teardown and reopen for login, case, evidence metadata, map point, routing snapshot, idempotency replay, officer work, administrative-closure assessment, citizen dispute and evidence-backed escalation export. | PostgreSQL/PostGIS persistence, Dockerized service restart, process-level Uvicorn restart. |
| Notification recipient contract regression | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_notifications.py tests/test_contracts.py -q --tb=short` | `13 passed, 17 warnings` in 11.40s | Notification outbox payloads for case creation and officer-response verification include explicit `recipient_id` before consumer delivery, matching the event contract. | Live worker delivery and PostgreSQL `SKIP LOCKED` behavior. |
| RTI AG-UI authentication regression | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_rti.py tests/test_contracts.py -q --tb=short` | `6 passed, 17 warnings` in 8.36s | Anonymous AG-UI POST is rejected; RTI packet/handoff behavior and contracts still pass on SQLite. | Deployed runtime auth and durable AG-UI checkpointing. |
| Vision provider failure regression | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_vision_provider.py tests/test_vision_jobs.py tests/test_domain_catalogue.py tests/test_contracts.py -q --tb=short` | `13 passed, 17 warnings` in 9.90s | Mocked Gemini failures no longer save fallback keyless assessments or successful job results; degraded provider events remain recorded. | Live Gemini compatibility and real worker execution. |
| Security boundary regression | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_security_boundaries.py tests/test_api.py tests/test_contracts.py -q --tb=short` | `31 passed, 17 warnings` in 39.55s | Cross-tenant draft submission is denied without side effects; draft mutation after confirmation blocks case creation until current-version reapproval; adjacent API and contract regressions still pass. | Full adversarial/security audit across all endpoints. |
| Fixture and RTI capability focused suite | `cd backend; .\.venv\Scripts\python.exe -m pytest tests/test_contracts.py tests/test_rti.py -q --tb=short` | `5 passed, 17 warnings` in 13.00s | Source-tree capability and RTI paths that read civic fixtures. | Dockerized fixture availability until Docker can run. |
| Full non-opt-in browser suite | `cd apps/web; $env:NAGARSUNO_PLAYWRIGHT_CHANNEL='chrome'; npx playwright test` | Latest: `12 passed, 2 skipped` in 1.1m | Frontend-to-backend browser flows for analytics, composers, cancellation, officer work, principal geotagged case, related issue linking, escalation and RTI handoff against local services after route-level lazy loading. | Guarded Deepgram live microphone journeys; Dockerized browser/deployment environment. |
| Public ngrok citizen smoke | `cd apps/web; $env:NAGARSUNO_WEB_URL='https://john-cathedral-sprig.ngrok-free.dev'; $env:NAGARSUNO_PLAYWRIGHT_CHANNEL='chrome'; $env:NAGARSUNO_NGROK_SKIP_WARNING='1'; npx playwright test e2e/composer-accessibility.spec.ts -g "public landing composer uses chatbox controls"` | `1 passed` in 6.5s | Public ngrok URL reaches the citizen landing/composer surface and carries typed text into the authenticated citizen app through the Vite proxy. | Full public principal journey, production deployment, live provider behavior. |
| Public ngrok principal journey | `cd apps/web; $env:NAGARSUNO_WEB_URL='https://john-cathedral-sprig.ngrok-free.dev'; $env:NAGARSUNO_PLAYWRIGHT_CHANNEL='chrome'; $env:NAGARSUNO_NGROK_SKIP_WARNING='1'; npx playwright test e2e/principal-journey.spec.ts` | `1 passed` in 21.7s | Public ngrok URL executes the geotagged citizen principal journey through the Vite proxy. | Production deployment, live provider behavior, PostgreSQL/S3/worker infrastructure. |
| RTI handoff browser regression | `cd apps/web; $env:NAGARSUNO_PLAYWRIGHT_CHANNEL='chrome'; npx playwright test e2e/rti-agent-handoff.spec.ts` | Latest: `1 passed` in 6.3s | RTI handoff remains honest after dynamic consent policy-version wiring and authenticated AG-UI bearer forwarding. | Exact consent request body assertion; Dockerized browser/deployment environment. |
| Focused composer browser suite | `cd apps/web; $env:NAGARSUNO_PLAYWRIGHT_CHANNEL='chrome'; npx playwright test e2e/composer-accessibility.spec.ts` | `5 passed` in 33.4s | Public/home/mobile/Hindi composer paths, mic/send UI swap and evidence upload handoff. | Live provider transcription. |
| Environment template coverage check | Static scan of literal `os.getenv`, `os.environ`, `import.meta.env`, and `process.env` names against `.env.example` | `missing: none` | `.env.example` covers statically discoverable runtime/frontend/test env names; dynamic Deepgram boolean options are intentionally listed. | Semantic correctness of deployed values; guarded infrastructure/provider behavior. |
| Frontend TypeScript check | `cd apps/web; npx tsc --noEmit --pretty false` | Passed | Type safety for RTI consent policy-version change and frontend source. | Runtime behavior beyond type checks. |
| Frontend production build | `cd apps/web; npm run build` | Latest: passed in 1m06s; main `index` chunk reduced to `493.63 kB` minified / `150.59 kB` gzip; large lazy-chunk warning remains. | TypeScript, production Vite bundling and route-level lazy loading. | Runtime behavior beyond static build; lazy MapLibre/Mermaid/Copilot-related chunks still exceed 500 kB. |

## Test Categories

### Deterministic Offline Tests

These run without live external providers by default and may use SQLite or mocked provider calls.

- Default backend `pytest` suite.
- Contract generation checks in `backend/tests/test_contracts.py`.
- Unit/provider-shape tests for Deepgram/Wispr/Gemini adapters that monkeypatch HTTP clients or providers.
- Frontend `npm run build` and `npx tsc --noEmit --pretty false`.

### Mocked Integration Tests

These verify application boundaries without calling real paid/external services.

- `backend/tests/test_voice_simulation.py` monkeypatches Deepgram and Wispr transcription paths.
- `backend/tests/test_vision_jobs.py` uses fake Gemini providers for success/failure paths.
- `backend/tests/test_escalation_sources.py` monkeypatches the external submission provider.
- Browser tests seed data through the local API and validate real UI/API behavior, but they do not prove live provider operation unless their guarded env vars are set.

### Guarded Live / Infrastructure Tests

These are intentionally skipped unless explicit environment variables and disposable services are configured.

| Test file | Guard | Current status |
| --- | --- | --- |
| `backend/tests/test_postgres_integration.py` | `TEST_POSTGRES_URL` must be set and match `DATABASE_URL`. | Skipped in default suite. |
| `backend/tests/test_s3_integration.py` | `TEST_S3_ENDPOINT`, `TEST_S3_ACCESS_KEY`, `TEST_S3_SECRET_KEY`. | Skipped in default suite. |
| `backend/tests/test_broker_integration.py` | `TEST_POSTGRES_URL`, `TEST_BROKER_URL`, matching `DATABASE_URL` and `CELERY_BROKER_URL`. | Skipped in default suite. |
| `backend/tests/test_live_stream.py` | `TEST_LIVE_STREAM=1`. | Skipped unless explicitly enabled. |
| `backend/tests/test_pdf_export.py` | Local Chromium executable. | Environment dependent. |
| `apps/web/e2e/live-voice-deepgram.spec.ts` | `NAGARSUNO_DEEPGRAM_E2E=1`, `NAGARSUNO_FAKE_AUDIO`, Deepgram-enabled backend. | Two browser tests skipped in latest full suite. |

## Warning Classification

Latest backend runs consistently reported 17 warnings:

```text
.venv\Lib\site-packages\langsmith\_internal\_beta_decorator.py:92: DeprecationWarning:
'asyncio.iscoroutinefunction' is deprecated and slated for removal in Python 3.16;
use inspect.iscoroutinefunction() instead
```

Classification: P2 dependency deprecation warning.

Current assessment:

- The warning originates in the installed `langsmith` dependency path under `.venv`, not in NagarSuno source.
- The warning did not fail current Python/test execution.
- It may become relevant when running on Python 3.16 or when LangSmith is upgraded transitively.

Resolution plan:

- Do not suppress yet; keep visible while the project is being hardened.
- Pin or upgrade the dependency stack in a controlled pass if Python 3.16 compatibility becomes a target.
- Reclassify if the warning changes source, count, or becomes an application warning.

## Known Test Evidence Gaps

- No Docker/Compose validation: `docker --version` fails because Docker is unavailable.
- No current live Wispr Flow run with a real org key.
- Latest full browser suite skipped Deepgram live microphone tests.
- No current live Gemini image classification run.
- No current live S3/PostgreSQL/PostGIS/Redis worker run.
- No measured performance baseline yet.
- Dedicated adversarial coverage has started for core case creation; wider endpoint/security audit remains incomplete.

## Required Next Testing Work

1. Extend restart/persistence coverage to process-level Uvicorn restart and PostgreSQL/PostGIS when disposable infrastructure is available.
2. Expand security/adversarial API tests beyond the new case-creation boundary coverage, including escalation/source ownership, session revocation and prompt/tool-injection-like user content.
3. Add provider failure tests for malformed Deepgram/Wispr/Gemini responses where gaps are found.
4. Run guarded live tests only when credentials/disposable services are explicitly available and authorized.
5. Run Docker/Compose validation in a Docker-enabled environment and record exact output.
