# NagarSuno backend completion plan

Reviewed against the FastAPI application in `backend/app`, migrations `001`–`030`, the test suite, and the handover contract the frontend is expected to consume. This is the inventory of what is still incomplete. Implemented behavior is left in place. Nothing below is reported as done until a test in this repository has actually passed.

The running contract is the JSON this API already returns. Do not wrap existing responses in a new `{data, meta}` envelope, and do not rename working paths. The React client already calls these routes. New work extends that contract.

## Production rules for the remaining work

- Domain rows stay authoritative. Graph checkpoints, object storage, and the broker are not a second source of truth.
- A simulated integration stays labeled simulated. No endpoint may imply that a complaint or escalation was sent to an authority.
- Administrative outcome, jurisdiction, image category, and recurrence are stored only when a caller or a versioned data source supplies them. They are not inferred by scanning words in a complaint or an officer's sentence.
- Schema changes go through Alembic. Secrets and real citizen data stay out of the repository.
- Each slice gets regression tests for the failure and the success path. PostgreSQL, Docker, and live providers are recorded only after they are actually run.

## Implementation order

1. **In progress.** Publish the case transitions that are already stored on the timeline but never become private notifications. Expose the stored department graph and the evidence-assessment history as reads.
2. Explicit officer declaration of administrative outcome, and a single case lifecycle that can be cancelled and reopened without a second conflicting status.
3. Idempotency for citizen verification, task completion, and escalation approval. Conversation workflow state as one recoverable resource.
4. Read models the client cannot derive safely: officer case queue, task detail, issue history. Analytics computed from stored rows, with no invented score.
5. Consent purposes that currently have a name and no behavior. Account export gaps that can be closed from the application database. Account deletion that states exactly what remains.
6. Handover artefacts generated from the running OpenAPI schema: event catalogue, error codes, examples.
7. External systems that cannot be completed honestly in this repository alone: LiveKit, Sarvam, a live vision model, verified civic boundaries, object reconciliation against a real bucket, and the Compose stack. Each stays unavailable until the dependency is configured and a test passes.

---

## 1. Identity and sessions

**Present.** Registration, Argon2 passwords, 15-minute access tokens, hashed rotating refresh tokens, session logout, development-only demo login, and a database counter that limits login to 20 attempts a minute per direct client address.

**Incomplete.**

- Registration and refresh are not limited. A client can create accounts or rotate tokens without the login counter.
- The login counter is a read-then-insert. Two database sessions can both observe 19 attempts and both insert. It is not a distributed atomic limiter, and it trusts `request.client.host`, which is wrong behind a reverse proxy until the proxy is authenticated.
- There is no list of sessions, no revocation of every session, and no password change. Logout revokes only the session inside the presented access token.
- Roles are a string: `citizen`, `officer`, `admin`. There is no permission catalogue. Object checks exist for drafts, cases, and assigned tasks, but several officer reads still depend on "assigned somewhere on the case" rather than the task being acted on.
- Development startup mints a process-local JWT secret when `JWT_SECRET` is unset, so sessions die on restart. That is acceptable only for development and is already rejected outside development.

**Production approach.** Put registration, refresh, and login through one counter that inserts the attempt and enforces the limit in the same statement, keyed by purpose and a trusted client identity. Add an authenticated session list and "revoke other sessions". Do not add a proxy allow-list until the deployment names the proxy.

## 2. Complaint draft and case lifecycle

**Present.** Versioned drafts, confirmation, routing snapshot invalidation, idempotent submission, separate issue and case rows, department tasks with one prerequisite, and row locks around draft edits and submission on PostgreSQL.

**Incomplete.**

- `citizen_cases.status` and `citizen_cases.lifecycle_status` describe the same case in two vocabularies. Submission leaves both at `ASSIGNED`. A task action sets lifecycle to `IN_PROGRESS` and leaves status at `ASSIGNED`. An official response sets status to `AWAITING_CITIZEN_VERIFICATION` and does not move lifecycle. A dispute changes status and citizen verification only. Confirmation sets status to `RESOLVED` and lifecycle to `CLOSED`. Escalation sets status to `ESCALATION_DRAFTED` and leaves lifecycle untouched.
- `CANCELLED` is rejected by task and response writes and is backfilled by migration 021, but no API writes it. A citizen cannot withdraw a complaint. An officer cannot reopen a completed task. A closed case cannot return to work when the citizen disputes after confirmation, because confirmation is refused unless status is `AWAITING_CITIZEN_VERIFICATION`.
- Citizen feedback, dispute, task actions, and escalation approval have no idempotency key. A lost response followed by a retry is safe only when the first request already changed the status gate.
- `administrative_outcome` becomes `RESPONSE_RECORDED` for every officer response. That records existence of a response. It does not record whether the officer is leaving the case open or declaring an administrative closure, and it must not be guessed from the response sentence.

**Production approach.** One transition function owns both columns. The officer response body gains an explicit declaration, `OPEN` or `ADMINISTRATIVELY_CLOSED`, stored beside the text. Add citizen cancellation and officer reopen as their own transitions with reasons, row locks, and timeline events. Add idempotency keys with request hashes, using the same pattern as official responses.

## 3. Domain events, notifications, and SSE

**Present.** `case.created` and `resolution.verification.requested` are written in the same transaction as the domain change. A Celery task creates one in-app notification per outbox row. SSE at `/api/v1/events/stream` tells the owner to reload notifications. `/api/v1/cases/{id}/events/stream` replays the latest 100 timeline rows as `case.activity` for the owner, an assigned officer, or an administrator.

**Incomplete.**

- Assignment, task completion, unblocking, dispute, citizen confirmation, escalation draft, approval, and export are timeline rows only. The assigned officer is not notified of a dispute. The citizen is not notified that a blocked task became ready.
- The requested catalogue is absent as durable events: conversation turns, draft updates, evidence analysis, `department.task.blocked` at creation, `issue.linked`, `issue.recurrence.detected`, `provider.degraded`, `provider.recovered`, and `escalation.submitted`.
- Notification SSE is an invalidation signal, not an ordered log. It has no `Last-Event-ID`, no per-event payload, and a 100-row fingerprint. Case SSE is not a complete replay when more than 100 events arrive between polls.
- There is no `/conversations/{id}/events` stream and no `/jobs/{id}/events` stream.
- The consumer still skips event types it does not know. A new type that is written and omitted from the message table will sit unpublished forever.

**Done in this session, SQLite only.** Assignment, completion, unblocking, dispute, confirmation, and escalation draft, approval, and export preparation are written to the outbox in the same transaction as the domain change. The consumer delivers them to the case owner or the officers assigned at that moment. Messages stay generic. Complaint text is not copied into the notification. Unassigned cases do not invent a recipient. A failed commit leaves the task state and the outbox row unwritten. A missing recipient is retained with `RECIPIENT_NOT_FOUND`.

**Still after this session.** Typed SSE for each catalogue event, conversation and job streams, and events for stages that do not exist yet (recurrence, provider health, external submission).

## 4. Text intake and LangGraph

**Present.** A bounded validation graph collects category, description, and location in English. Clarification uses a checkpoint that stores position and prompt metadata, not the answer, and rebuilds itself when the checkpoint runs ahead of the database. Approval is a second checkpointed graph. Text and simulated voice share a revision and an idempotency key.

**Incomplete.**

- Clarification and approval are not one workflow. There is no `POST /conversations/{id}/resume`, `GET /conversations/{id}/state`, `POST /conversations/{id}/cancel`, or `GET /conversations/{id}/events`. State is folded into the conversation document.
- The graph does not call a language model. There is no provider fallback because there is no provider. Preference language does not change intake. Hindi, Kannada, Tamil, Telugu, and Malayalam can be stored as a preference and cannot be understood.
- Optional personal memory is never loaded into the intake state. Consent for `EXTERNAL_LANGUAGE_MODEL_PROCESSING` is recorded and unused.
- A successful clarification still depends on the conversation row. The checkpoint is not the record of the draft.

**Production approach.** Keep the database authoritative. Add a state resource that reports the stored pending field, interruption type, and permitted action. Do not add a model call until a provider is configured, and then only after the matching consent. Do not put memory into the prompt until the owner has optional-memory consent and the field is on an allow-list already stored by the API.

## 5. Voice

**Present.** Authenticated, consent-gated simulated sessions. Final turns use the text intake path, with idempotency and the shared revision. Capabilities report live speech as unavailable. Demo scenarios are typed transcripts.

**Incomplete.** `POST /voice/transcribe` and `POST /voice/synthesize` do not exist. No LiveKit session, Sarvam adapter, audio fixture, or streaming transcript exists. `MICROPHONE_PROCESSING`, `EXTERNAL_SPEECH_PROCESSING`, and `RAW_AUDIO_RETENTION` are consent names with no storage or provider behind them. A saved preference of `voice` does not open a microphone.

**Production approach.** Leave live speech unavailable and labeled. Add a provider port that refuses to start unless configuration, consent, and a per-session confirmation are all present. Do not accept audio and pretend to transcribe it.

## 6. Image evidence and jobs

**Present.** JPEG and PNG are decoded, re-encoded, and stripped. Bytes default to the database. Optional S3-compatible storage tracks the upload before the bytes move, checks the checksum, and schedules deletion. Keyless assessment reports dimensions only. Gemini is optional, consent-gated, and tested with mocked HTTP. Image jobs have states, idempotency, cancellation while queued, and an `UNKNOWN` state when a call's outcome is uncertain.

**Incomplete.**

- `GET /evidence/{id}/assessments` does not exist. Clients can read the latest assessment or one id, not the history.
- `POST /evidence/compare` does not exist. Before-and-after is not a stored relationship.
- There is no download path separate from `/content`.
- No classifier and no I-JEPA adapter exist. Keyless mode correctly returns no category. Live Gemini has not been called.
- Database blobs are not moved when object storage is turned on. There is no job that compares active metadata with the bucket. Deletion cannot promise removal from versions, replicas, backups, or a late upload.
- Job progress is poll-only. A worker crash after the provider accepts a call is not retried, by design, but the operator has no reconciliation report.

**Done in this session.** `GET /api/v1/evidence/{id}/assessments` returns every stored assessment, in creation order, to the same people who can already view that evidence. An empty history is an empty list. A hidden or missing asset is 404.

**Still open.** Comparison, bucket reconciliation, and any live model. Those wait for a configured store or a configured model and a test that uses them.

## 7. Location, jurisdiction, nearby issues, recurrence

**Present.** Draft coordinates with source and uncertainty. Nearby suggestions on a draft use PostGIS `ST_DWithin` when that database is connected, and a bounded distance fallback on SQLite. Other people's public locations are coarsened. `GET /issues/geojson` pages public mapped reports. Nothing is merged automatically.

**Incomplete.**

- No geocoder, reverse geocoder, or jurisdiction resolver. Capabilities already say `maps.geocoder` is false. `GET /jurisdictions` and geometry do not exist. No boundary dataset is in the repository, so a verified ward or agency ownership cannot be claimed.
- `GET /issues/nearby`, `GET /issues/clusters`, `GET /issues/{id}`, `GET /issues/{id}/history`, and `GET /issues/{id}/recurrence` do not exist. Nearby discovery is only `GET /complaint-drafts/{id}/related-issues`.
- Coarsening to a grid can omit a genuinely nearby public report. The API says so. It does not record a link, a duplicate decision, or a recurrence. There is no citizen confirmation step for "this is the same issue".

**Production approach.** Add read models over issues that already exist, with the same ownership and coarsening rules. Recurrence stays absent until a person confirms a link. Do not add a boundary table full of invented polygons.

## 8. Routing and agencies

**Present.** `backend/app/data/routing_rules.json` is a versioned demonstration rule set. Drafts store the rule hash, reasons, and dependency plan. A changed file forces unsubmitted drafts through review again. `POST /routing/evaluate` previews that result. Jurisdiction is reported unverified.

**Incomplete.**

- The matcher still treats category membership and required phrases as sufficient. The rule file itself warns that negation can be misread. That limitation stays until routing is an explicit selection, not a phrase test.
- `GET /routing/rules` and `GET /agencies` do not exist, so a client cannot show the rule set the server actually loaded without submitting a draft.
- After submission, an officer cannot record a corrected agency. Reassignment of a person is not the same as changing which department is responsible.
- There is no `GET /cases/{id}/dependencies` resource. The graph is embedded in the case document only.

**Done in this session.** `GET /api/v1/cases/{id}/dependencies` reads the stored tasks, including the prerequisite task id and the blocked flag. It does not re-run the matcher. The response says the graph is simulated and jurisdiction is not verified. Someone who cannot read the case receives 404.

**Still open.** Publishing the loaded rule set, and an officer correction that stores a new routing snapshot with a reason and a new review, without editing the complaint text to game a phrase list.

## 9. Officer operations

**Present.** An administrator assigns a task to an officer. The assigned officer can record a note, complete a task that is not blocked, upload a work photo, and record an official response with an optional idempotency key. Completing a prerequisite moves a dependent from `BLOCKED_BY_DEPENDENCY` to `READY`. Uploads recheck assignment after the file is processed.

**Incomplete.**

- `GET /officer/cases` and `GET /tasks/{id}` do not exist. `GET /officer/tasks` returns id, case, agency, action, and status. The complaint text is available only by opening the case.
- `POST /tasks/{id}/acknowledge`, `/complete`, `/reopen`, and `/reassign` do not exist. Completion is a boolean on `/actions`. An officer cannot hand a task to another officer. An administrator can reassign.
- `POST /cases/{id}/resolution/review` does not exist. A new assessment is created inside the response, the task action, the work-photo upload, and citizen feedback. It is not created for assignment, escalation, or a later edit of an official response (responses are immutable).
- A task can be set `IN_PROGRESS` more than once. Each call adds a timeline row and a new assessment when a response already exists. There is no idempotency key.

**Production approach.** Add the queue and task reads from rows the caller is already allowed to see. Split acknowledge, complete, and reopen into locked transitions. Keep reassignment on the administrator unless the product decides officers may hand work over, and then record both officers.

## 10. Resolution integrity

**Present.** Official response text is stored separately from versioned assessments. Snapshots record incomplete tasks, blocked tasks, response evidence, work photos available at the time, and whether the citizen had confirmed or disputed. Citizen decisions are bound to the assessment version. A work photo after a response creates a new snapshot. Closed and cancelled cases reject uploads. Physical resolution is always false.

**Incomplete.**

- The assessment outcome is a priority ladder: citizen decision, then any incomplete task, then missing response evidence, otherwise waiting for the citizen. It does not record an officer-declared administrative result.
- Reassessment does not run for assignment, escalation, or case cancellation, because those transitions are not modeled as inputs of the snapshot hash.
- History is append-only, which is correct, but a client cannot ask "which snapshot was current when this photo arrived" except by reading every version.

**Production approach.** Add the officer's declaration to the snapshot source hash so a later declaration cannot silently reuse an old snapshot. Keep physical resolution false unless a separate verification source exists. There is no such source in this system.

## 11. Escalation

**Present.** One dossier per case and creation key. The preview lists case-scoped ids. Approval binds version and a hash of the text plus the manifest when a manifest exists. Text edits clear the manifest and the approval. Text, JSON, and PDF exports record preparation. PDF uses Chromium and bundled Noto fonts and fails closed when text cannot be recovered. Nothing is sent outward.

**Incomplete.**

- `POST /escalations/{id}/submit` does not exist. `EXTERNAL_ESCALATION_SUBMISSION` consent is unused. `sent` is always false. That is the honest state until a destination exists.
- The manifest does not check that a sentence in the draft is supported by the record it names. Records can change after the snapshot.
- Docker Chromium has not been run. PostgreSQL concurrency for simultaneous edit and export was added for earlier revisions and has not been re-run for every later combination.
- Preparing an export can be repeated. Each preparation adds an audit row. That is intentional, and it must stay distinguishable from delivery.

**Production approach.** Keep submission refused, with a stable error, until a destination and a consent check exist. Fact-level citations need a structured fact list the citizen approves, not a scan of the prose.

## 12. Analytics

**Present.** `GET /api/v1/analytics/overview`, `/categories`, `/dependencies`, `/recurrence`, and `/neglect` are live read models over stored rows the caller can already read. Administrators see all stored cases, officers see assigned cases, and citizens see only their own cases. The recurrence report counts confirmed issue links only. The neglect route returns stored indicators and explicitly reports that no score is available.

**Incomplete.** These routes are backend-only in this pass. PostgreSQL scale, frontend presentation, and any production reporting export remain unverified. No neglect score exists, by design.

**Production approach.** Counts and ages come from case, task, and assessment rows the caller is allowed to see. An administrator sees the operation. A citizen does not see another person's complaint in an aggregate that can be narrowed to one person. Do not add a neglect score that multiplies invented weights. If a score is added, publish the formula and the inputs beside the number.

## 13. Consent, preferences, memory, export, deletion

**Present.** Append-only consent decisions. Conversation storage gates new messages. Optional memory has its own consent, revocation deletes those rows from the active database, and an hourly task deletes expired rows. Preferences store language, channel, and a slow-speech flag. Data export is an authenticated, paginated, owner-scoped live view of application rows, including session metadata without refresh hashes, intake turns, deletion jobs, case operations without request hashes or idempotency keys, escalation export audit rows, and object metadata without object keys or bytes. Conversation deletion removes messages, turns, and simulated voice sessions, preserves the complaint, and retries checkpoint cleanup.

**Incomplete.**

- The export is not a snapshot. Pages can miss rows committed between requests. It omits password hashes, session secrets, checkpoint bodies, backups, deleted historical rows, object keys, and uploaded image bytes on purpose.
- There is no account deletion and no backup erasure.
- `GET /memory/preferences` and `PUT /memory/preferences` are not separate from `/users/me/preferences`. `POST /memory/export` does not exist; export is the data-export API.
- Consent purposes for microphone, external speech, external language model, raw audio, evidence sharing, and external submission do not gate a feature, because those features are not built.
- Saved language and voice preferences do not change intake or speech.
- Memory is not available to intake.

**Production approach.** Close the export gaps that are rows in the application database, and name every class that remains outside it. Account deletion needs its own job, with the same honesty as conversation deletion: complaints that must be retained stay, and backups are listed as not erased.

## 14. API contract and handover files

**Present.** FastAPI generates OpenAPI at `/openapi.json` while the process is running. Errors are FastAPI's `detail` string. Success bodies are the resource itself. Idempotency is a header on submission, text turns, image jobs, escalation creation, and optionally official responses.

**Incomplete.**

- `contracts/openapi.json`, `events.json`, `error_codes.json`, `capability_schema.json`, and the example files are not in the repository.
- Clients cannot branch on a stable error code. They only have an HTTP status and a sentence.
- Several handover paths were never created. The implemented substitutes are listed in the appendix. Building a second path with the same behavior would split the client.

**Production approach.** Generate the contract files from the running schema in a test, so they cannot drift by hand. Add an error code on new failures first, then on existing failures without removing `detail`, so the current client keeps working.

## 15. Deployment, data stores, and operations

**Present.** Compose defines PostGIS 16 with PostGIS 3.7, Redis 7, MinIO, storage init, the API, the worker with embedded beat, and the web image. Migrations through 030 and selected concurrency tests have passed on disposable PostgreSQL 17 and 18. A Valkey broker test has run a worker outside Docker. SQLite is the default for local tests.

**Incomplete.**

- `docker compose up` has not been executed in this environment. The Compose database major version is not the version the integration tests used.
- One worker process runs Celery beat. A second replica would schedule duplicate cleanup.
- There are no metrics, traces, or structured request logs. Readiness checks that the database answers `SELECT 1` and does not check the broker or the object store.
- PDF rendering in the Compose image has not been run. Root Chromium is configured without a sandbox.
- The login limiter and the outbox poll do not have a measured limit under concurrent connections.

**Production approach.** Run Compose when Docker is available and record the result. Until then the stack stays unverified. Split beat into one replica before any horizontal scale-out.

## Appendix. Handover paths that are not implemented

| Requested path | What exists now |
| --- | --- |
| `POST /conversations/{id}/resume` | Approval resume is `/approval-workflows/{id}/resume`. Clarification resume is the next message. |
| `GET /conversations/{id}/state` | Implemented as `GET /api/v1/conversations/{id}/state`. |
| `POST /conversations/{id}/cancel` | Implemented as `POST /api/v1/conversations/{id}/cancel`; it retains a cancelled intake record and does not delete complaint data. |
| `GET /conversations/{id}/events` | Implemented for stored conversation turn/cancellation domain events. |
| `POST /voice/transcribe`, `POST /voice/synthesize` | `POST /api/v1/voice/transcribe` is Deepgram-backed when configured and consented; `POST /api/v1/voice/synthesize` refuses with 503 because no TTS provider is configured. |
| `GET /evidence/{id}/download` | Implemented as an authenticated attachment response sharing the existing content permission and checksum path. |
| `GET /evidence/{id}/assessments` | Implemented. History is ordered and uses the existing evidence visibility check. |
| `POST /evidence/compare` | Implemented as a metadata-only comparison for visible citizen evidence and task evidence; it does not infer visual match or physical resolution. |
| `GET /locations/search`, `POST /locations/reverse`, `POST /locations/resolve-jurisdiction` | Absent. |
| `GET /jurisdictions` and geometry | Absent. |
| `GET /issues/nearby` | `GET /complaint-drafts/{id}/related-issues` |
| `GET /issues/clusters`, `GET /issues/{id}`, history, recurrence | Absent. |
| `GET /routing/rules`, `GET /agencies` | `POST /routing/evaluate` returns the preview for one text. |
| `GET /cases/{id}/dependencies` | Implemented from the stored tasks. The case document still includes the tasks as well. |
| `GET /officer/cases`, `GET /tasks/{id}` | `GET /officer/tasks` |
| `POST /tasks/{id}/acknowledge`, `/complete`, `/reopen`, `/reassign` | `POST /tasks/{id}/actions` and admin `POST /tasks/{id}/assign` |
| `POST /cases/{id}/resolution/review` | Assessments are written by response, task, evidence, and feedback handlers. |
| `POST /escalations/{id}/submit` | Absent. Exports set no destination. |
| `GET /analytics/*` | Implemented as role-scoped live read models without an invented neglect score. |
| `GET /jobs/{id}/events` | Implemented as a pollable read model, not a live stream. |
| `GET /memory/preferences`, `POST /memory/export` | Preferences and data-export routes under `/users/me` |

## This session

The default SQLite suite passed 79 tests, with 19 skipped. Those skips are the opt-in PostgreSQL, object-store, broker, and live-server tests. PDF rendering ran in this process. Docker was not started.

Shipped from the first implementation step:

- Transactional notices for assignment, task completion, unblocking, dispute, citizen confirmation, and escalation draft, approval, and export preparation.
- The stored dependency read.
- The evidence-assessment history read.

The next implementation step is section 2: one case lifecycle, an explicit officer administrative declaration, and cancellation. Do not infer that declaration from the response text.
