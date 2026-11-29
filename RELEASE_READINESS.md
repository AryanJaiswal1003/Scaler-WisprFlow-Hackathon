# NagarSuno RC1 Readiness

Status date: 2026-11-29.

Overall verdict: CONDITIONALLY READY for continued hackathon integration work, NOT READY for production. The main remaining blockers are live provider credentials/verification, full jurisdiction boundary ownership and deployment verification.

## Release Gates

Live integrations: 1/5

- Minimum provider stack selected: READY. Use one STT provider, Gemini Vision if credentials/model are available, Azure embeddings only when semantic matching is required, and a local test receiver for escalation.
- Actual LLM inference verified: NOT READY. No general live reasoning LLM adapter is implemented in the current backend.
- Live voice verified: NOT READY. Deepgram and Wispr Flow adapters exist, but no credentials were available in this run.
- Actual image analysis verified: NOT READY. Gemini adapter exists, but no live credentials/model were available in this run.
- Capability reporting accurate: CONDITIONALLY READY. Routing now reports source-backed rules; provider endpoints still distinguish configured/unverified rather than verified operational.

Civic intelligence: 3/5

- Official civic knowledge collected: READY for first Bengaluru seed.
- Jurisdiction rules verified: CONDITIONALLY READY. Broad responsibility is sourced; exact boundary/asset ownership is not verified.
- Source-backed department routing: READY for covered categories, with mandatory manual review.
- Dynamic complaint decomposition: CONDITIONALLY READY. Dependency representation exists and is acyclic; category-level decomposition remains limited by intake fields.
- Interdepartmental dependencies validated: CONDITIONALLY READY. Road-after-water dependency is represented and tested; real authority-specific dependency validation remains pending.

Agent engineering: 1/5

- Context construction verified: CONDITIONALLY READY from existing intake/workflow tests; not yet audited against the full RC1 context taxonomy.
- Persistent memory verified: CONDITIONALLY READY from existing optional memory and checkpoint tests; service-restart coverage remains limited.
- Tool authorization tested: READY for selected security boundaries and routing correction tests.
- Agent evaluation completed: NOT READY. The 60-scenario AI evaluation framework has not been implemented.
- Escalation idempotency and recovery tested: CONDITIONALLY READY. Basic duplicate prevention exists; ambiguous network failure and concurrent external submission recovery still need focused tests.

Release engineering: 2/6

- 17 warnings investigated: CONDITIONALLY READY. Current focused run still shows 17 LangSmith deprecation warnings.
- 21 reported skipped tests reviewed: NOT READY.
- Frontend bundle optimized: NOT READY.
- Reproducible deployment verified: NOT READY. Docker remains unverified in this environment.
- Complete cross-role demo executed: CONDITIONALLY READY for deterministic local demo path; NOT READY for live provider path.
- RC1 readiness independently reviewed: NOT READY.

Current score: 7/21 READY, with several CONDITIONALLY READY gates that still need live evidence.

## Latest Verification

Latest end-to-end integration pass:

- `.\.venv\Scripts\python.exe -m pytest -q --tb=short` -> `129 passed, 19 skipped, 17 warnings`.
- `npm test -- --run` in `apps/web` -> `8 passed` across `3` files.
- `npm run build` in `apps/web` -> passed with the existing Vite large-chunk warning.
- `NAGARSUNO_PLAYWRIGHT_CHANNEL=chrome npx playwright test` -> `12 passed, 2 skipped`.
- `docs/SYSTEM_CAPABILITY_MATRIX.md` and `END_TO_END_VERIFICATION.md` record the current capability classification, repairs and remaining blockers.

The two skipped browser tests remain the opt-in Deepgram live microphone tests. Warnings: 17 LangSmith dependency deprecation warnings for `asyncio.iscoroutinefunction`.

## Immediate Owner Actions

Provide only the credentials selected for the minimum stack:

- One speech provider key: Deepgram or Wispr Flow.
- Gemini key and model only if live image analysis is required for the demo.
- Azure embedding keys only if semantic duplicate/evidence matching must be live.
- Authorized external escalation test endpoint only for controlled synthetic submission tests.

Do not provide real citizen data or real government submission credentials until the local receiver, consent review and idempotency tests pass.
