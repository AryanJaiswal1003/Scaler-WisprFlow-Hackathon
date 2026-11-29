# NagarSuno End-to-End Verification

Date: 2026-11-29

## Inspected

- Backend APIs, routing, case lifecycle, task dependency handling, analytics, map capabilities, contracts and default test suite.
- Frontend citizen home, landing composer handoff, officer desk, map, analytics, locale strings and browser journeys.
- Existing readiness evidence in `PROGRESS.md`, `FRONTEND_BUILD_REPORT.md`, `README.md` and release/deployment notes.
- Capability inventory in `docs/SYSTEM_CAPABILITY_MATRIX.md`.

## Defects Found And Repaired

- Department dependency regression: source-backed route order returned `road` before `water`, so the road task could appear ready instead of blocked. Fixed `routing.evaluate()` to order matched rules by configured dependencies and sorted persisted task views by the routing snapshot.
- Map provider hardcoding: MapLibre constructors embedded the tile style URL. Added backend `maps.style_url` capability backed by `MAP_STYLE_URL` / fixture config and wired the frontend to it.
- Silent frontend failures: analytics, citizen home, officer desk and map could hide query errors or look empty. Added visible unavailable states.
- Misleading analytics control: the scope slider was interactive without API effect. It is now disabled and labelled as prototype-only.
- Landing-to-home report text handoff failed in React dev StrictMode because session storage was removed during state initialization. Deferred cleanup after stable mount.

## Verification Commands

- `backend\.venv\Scripts\python.exe -m pytest tests/test_api.py::test_demo_login_capabilities_and_assigned_case_read tests/test_contracts.py -q --tb=short` -> `3 passed, 17 warnings`.
- `backend\.venv\Scripts\python.exe -m pytest tests/test_api.py::test_approval_idempotency_isolation_and_dependency tests/test_api.py::test_assigned_officer_resolution_dispute_and_escalation tests/test_case_lifecycle.py tests/test_task_completion.py::test_completing_the_prerequisite_unblocks_the_road_task -q --tb=short` -> `7 passed, 17 warnings`.
- `backend\.venv\Scripts\python.exe -m pytest -q --tb=short` -> `129 passed, 19 skipped, 17 warnings`.
- `npm test -- --run` in `apps/web` -> `8 passed` across `3` files.
- `npm run build` in `apps/web` -> passed; existing Vite large-chunk warning remains.
- `NAGARSUNO_PLAYWRIGHT_CHANNEL=chrome npx playwright test` in `apps/web` -> `12 passed, 2 skipped`.
- Live capability smoke: `/api/v1/system/capabilities` returned `maps.style_url`, public GeoJSON enabled and Bengaluru default center.

## Not Proven Here

- Docker Compose runtime, nginx web container, Redis worker, MinIO/S3 and Postgres/PostGIS deployment path.
- Live Deepgram microphone browser tests; both remain guarded by `NAGARSUNO_DEEPGRAM_E2E=1` and fake-audio/provider configuration.
- Live Wispr Flow application-level transcription, Gemini image classification, Azure semantic embeddings and authorized external civic submission.
- axe-core/Lighthouse, production load, concurrent browser tabs after this pass and human review of Hindi/Kannada copy.

## Evidence-Based Verdicts

- Frontend readiness: `CONDITIONALLY READY` for hackathon demo, with deterministic browser suite passing and live voice still opt-in/unverified.
- Backend readiness: `CONDITIONALLY READY`, with default suite green and production infrastructure/live providers still unverified.
- AI intelligence readiness: `CONDITIONALLY READY`; deterministic routing, evidence checks and orchestration are traceable, but general live LLM intake is not proven.
- Integration readiness: `CONDITIONALLY READY`; citizen/officer/map/analytics lifecycle is verified offline, while live providers and Docker are blocked.
- Security readiness: `CONDITIONALLY READY`; object-level tests pass, but adversarial prompt/tool-injection and production security review remain incomplete.
- Hackathon readiness: `CONDITIONALLY READY`; the pothole-plus-water dependency scenario is demonstrable with honest simulation labels.
- Production readiness: `NOT READY`; deployment, live-provider, operational security and load evidence are insufficient.
