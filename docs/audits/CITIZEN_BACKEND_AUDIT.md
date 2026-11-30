# Citizen application and backend audit

Checked 27 November 2026 against the supplied NagarSuno architecture, its 37-item backend release checklist, the current code, and the tests described below. The user clarified that the product is for citizens and retains a backend. Officer-side backend operations remain relevant because they supply the responses a citizen reviews; this audit does not recommend exposing an administrator application to citizens.

**Conclusion: the prototype is not yet complete or release-ready.** Its core internal complaint workflow is implemented and exercised by backend tests. Several requested capabilities are simulated, absent, or not verified under the deployment configuration. A working build and a green unit suite do not prove the whole platform works for citizens.

## Citizen-facing capabilities

| Capability | Current evidence and limitation |
| --- | --- |
| Accounts and sessions | Registration, login, rotating refresh tokens and logout are implemented; session and isolation tests exist. Demo login is development-only. The frontend stores refresh tokens in session storage, so deployment requires appropriate browser and XSS protections. Registration and refresh lack a comprehensive abuse-control layer. |
| Text reporting and review | English text turns create persistent conversations and editable drafts. The citizen must approve the current version before an idempotent internal case submission. Clarification and approval checkpoints are separate rather than one complete graph. Frontend code calls these APIs. |
| Voice | The accessible path is a typed transcript simulation; no microphone audio, speech recognition, LiveKit or Sarvam integration is implemented. Preference options do not imply non-English intake. |
| Photos | JPEG/PNG uploads are size- and pixel-bounded, decoded and re-encoded; the default image assessment checks dimensions and does not classify the issue. Optional Gemini code requires consent and per-request confirmation, but live provider/model compatibility has not been verified. Asynchronous processing requires a running worker. S3-compatible storage is optional, with deferred deletion and the operational limitations in README. |
| Place and map | User-entered coordinates and nearby candidates are implemented. The public GeoJSON feed generalizes locations and the web map requests it. Map tiles come from an external service; the map is not verified to work offline. Address geocoding and verified jurisdiction matching are unavailable. |
| Routing and progress | Versioned rules produce simulated department suggestions and dependencies. They are not verified government jurisdictions, asset ownership, actual authority assignments or official delivery. A case is stored internally; it is not sent to a government body. |
| Responses and verification | Original responses and versioned assessments are retained, with work, evidence and citizen verification distinguished from physical proof. A citizen can confirm or dispute the reviewed version. This depends on an officer-side process to record a response; no actual government response integration is connected. |
| Escalation | An owner can draft, review, approve and export a dossier; the hash binds approval to its version. It is not submitted externally. Citations are a source-ID inventory rather than full fact-level verification. |
| Privacy and data | Consent controls, optional memory, selected paginated data views and conversation deletion exist. The export is not a complete snapshot or archive; complete account erasure, backup erasure and remote object version/replica erasure are not implemented. The frontend does not currently poll the object-storage deletion status returned by the backend. |
| Live updates | Notification refresh and case activity streams have backend and frontend code. The stream is bounded, uses polling and can replay case events; it is not the complete typed event catalogue or guaranteed ordered replay. Current browser integration and production load are not independently verified. |

## Release checklist assessment

Statuses below are **partial/verified** only for the specifically named evidence. They are not blanket release approval. PostgreSQL results from earlier sessions predate the newest migrations and are not a current full-environment result.

| # | Required release criterion | Current assessment |
| --- | --- | --- |
| 1 | Clean keyless Docker startup | Unverified: Docker is unavailable here; Compose is configured but not run. |
| 2 | Migrations and seed initialization | Partial: fresh SQLite migration through 030 and earlier PostgreSQL through 028 passed. Newer PostgreSQL migrations and Compose initialization are unverified. Demo seeding is explicit. |
| 3 | Persistent database and evidence storage | Partial: SQLite and database image persistence are implemented; isolated MinIO storage was tested. Compose volumes, recovery and production retention have not been verified. |
| 4 | Health and provider capabilities | Partial: endpoints exist; readiness currently checks the database only, not every configured dependency. Provider configuration is not live-provider health. |
| 5 | Authentication and role enforcement | Partial: tests cover roles and sessions; external abuse controls and a broader deployment security review remain. |
| 6 | Persistent editable drafts | Implemented and exercised in SQLite tests; broader deployment recovery is not established. |
| 7 | Version-bound approval | Implemented and tested for stale versions and replay. |
| 8 | Idempotent submission | Implemented and tested; prior PostgreSQL concurrency checks exist. |
| 9 | Issue and case relationships | Implemented and exercised for the current model; verified real-world asset identity and linkage remain absent. |
| 10 | LangGraph execution | Implemented for bounded intake and separate approval/clarification workflows; not the full specified end-to-end orchestration. |
| 11 | Persistent checkpoints | SQLite and earlier isolated PostgreSQL checkpoint/restart tests exist; full workflow coverage is incomplete. |
| 12 | Clarification and approval interruptions | Implemented and tested separately, including recovery tests. |
| 13 | Context construction and memory retrieval | Incomplete: stored optional memory exists, but the specified integrated context builder and retrieval workflow do not. |
| 14 | Provider failure handling | Partial: mocked image-provider errors fall back honestly; broader provider registry and live integrations remain incomplete. |
| 15 | Voice simulation or configured input | Simulation is implemented and labeled; real audio is absent. |
| 16 | Text fallback | English text intake is implemented and tested. |
| 17 | Evidence upload and safe validation | Implemented and covered by image, consent and ownership tests; operational scanning and production storage controls are not established. |
| 18 | Honest structured image assessment | Keyless validation and mocked optional provider tests exist; no verified local classifier or evidence of classifier accuracy. |
| 19 | Live integration status | Missing capabilities are labeled; Gemini compatibility and deployment status remain unverified. |
| 20 | PostGIS jurisdiction matching | Not implemented. PostGIS nearby-distance selection exists and was previously tested. |
| 21 | Rules-backed authority routing | Simulated rules are implemented and tested; authorities and boundaries are not verified. |
| 22 | Department dependency execution | Implemented for the current deterministic rules and tested for blocked and released tasks; broader workflow coverage remains. |
| 23 | Related issue detection | Basic nearby/category candidate suggestions are implemented; recurrence, semantic matching and evaluation are not. |
| 24 | Preserve official response | Implemented and tested. |
| 25 | Resolution Integrity assessment | Deterministic, versioned assessment exists; response classification, complete reassessment coverage and independent physical verification remain absent. |
| 26 | Citizen dispute | Implemented and tested against the reviewed assessment version. |
| 27 | Grounded escalation and export | Draft and approved text/JSON/PDF exports exist; source manifest is not fact-level grounding, and PDF and deployment limitations remain. |
| 28 | Object-level controls | Tests cover multiple ownership and assignment paths, but a complete security review is not established. |
| 29 | Consent enforcement | Existing conversation, image and optional-memory gates are tested; full requested consent scope is incomplete. |
| 30 | No approval bypass | Current case and escalation version-bound gates are tested; this does not certify all possible future integrations. |
| 31 | Concurrency and replay tests | Selected PostgreSQL concurrency and SQLite replay tests exist; recent changes and all scenarios have not been covered on PostgreSQL. |
| 32 | Recovery after restart | Selected checkpoint and retry recovery tests exist; complete service, storage and broker recovery has not been proven. |
| 33 | Critical API journey | In-process authenticated journey tests and an earlier browser journey exist; the entire latest application has not been rerun end to end with production-like services in this audit. |
| 34 | Test evidence recorded | Results and known limitations are in PROGRESS.md and this audit. |
| 35 | OpenAPI exported | Runtime FastAPI OpenAPI exists; a checked, exported handover artifact and generated client were not established in this audit. |
| 36 | API errors and event contracts documented | Partial: README documents several endpoint contracts and stream limitations; the requested complete typed catalogue and consistent error envelope are not implemented. |
| 37 | Backend build report | PROGRESS.md and this audit report actual status; a complete release-gate report with all gates passed does not exist. |

## Verification in this audit

- Backend default suite: **79 passed, 19 skipped**, before the subsequent stream-token-expiry adjustment. Skips include opt-in services; this is not a PostgreSQL, Docker, or live-provider result.
- After the stream fix, notification-focused tests passed and an isolated real HTTP test passed: the stream closed on access-token expiration, the refresh endpoint issued a new token, subsequent notifications and case activity streamed, and logout terminated both streams. The test used a synthetic SQLite database and local Uvicorn process.
- Web `npm test`: **3 tests passed** in one test file. `npm run build` passed type-checking and Vite bundling; Vite warned about large chunks. These checks do not establish visual quality or a complete browser journey.
- Earlier browser and PostgreSQL results are described in FRONTEND_BUILD_REPORT.md and PROGRESS.md. They are historical and were not rerun for all current changes in this audit.

## Integration defects and next checks

1. The text-export helper `apiText` does not perform the automatic refresh used by the JSON and blob helpers; an expired access token can make the text download fail until another operation refreshes the session. No React change was made during this backend audit.
2. The case stream replays up to 100 events on each reconnect. The current web callback refreshes case data for every received event and does not deduplicate by ID, which can cause repeated requests; load impact is unmeasured.
3. The image-removal UI does not show or poll the S3 deletion job. A removed application record does not establish remote erasure.
4. Run a fresh, isolated browser journey with the current API, web client, worker and migrations; test reconnect/refresh, image processing and both mobile and desktop layouts. The current audit did not perform this full browser run.
5. Verify migrations 029 onward, storage cleanup and concurrent case events on disposable PostgreSQL, run the actual Compose stack, and test backup/recovery. Do not use the existing user database as disposable test data.
