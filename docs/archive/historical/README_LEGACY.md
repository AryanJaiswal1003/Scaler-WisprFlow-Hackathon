## NagarSuno

NagarSuno is a voice-first civic grievance prototype: citizens can report issues (potholes, garbage, broken streetlights, leaks) in **English, Hindi or Kannada**, attach evidence, and track status. Officers see assigned work, record actions, and submit updates.

This is a **hackathon demo**. All routing/authorities/escalation connectors are simulated unless explicitly configured. NagarSuno does **not** send complaints to real government departments by default.

## Live deployment and API

- **Live app (OCI)**: `https://129.159.236.63.nip.io`
- **API capabilities**: `https://129.159.236.63.nip.io/api/v1/system/capabilities`
- **API schema (OpenAPI)**: `https://129.159.236.63.nip.io/openapi.json`
- **GitHub repository**: `https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon`

## Quick start (hackathon judges)

Prereqs: **Git + Docker + Docker Compose v2**.

```bash
git clone https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon.git
cd Scaler-WisprFlow-Hackathon
docker compose up --build
```

Open:

- **Web app**: `http://localhost:3000`

Notes:

- **No `.env` file is required.**
- **No API keys are required to boot** and reach the main UI.
- Features that require paid/optional providers show a clear “not configured” message instead of crashing.
- API is also available on `http://127.0.0.1:8000` (bound to localhost only).

## Feature availability (verified)

| Feature | Works without API keys | Works with providers configured | Verification |
|---|---:|---:|---|
| Web UI loads | Yes | Yes | Verified on OCI (`/`) |
| Demo citizen/officer login | Yes | Yes | Verified on OCI (isolated demo identities) |
| Text-based complaint intake (conversation) | Yes | Yes | Verified on OCI (`/api/v1/conversations`) |
| Evidence upload + download | Yes (DB-backed) | Yes | Verified on OCI (`/api/v1/evidence`) |
| Image classification | Keyless fallback only | Gemini / Azure optional | Verified: provider capability detection; live calls require keys |
| Live server speech-to-text | No | Deepgram / Wispr Flow | Verified: runtime reports “not configured” without keys |
| Server text-to-speech | No | Sarvam | Verified: runtime reports “not configured” without keys |
| External escalation submission | No | Configured HTTPS endpoint | Verified: disabled unless env is set |

## Architecture (local docker-compose)

```mermaid
flowchart LR
  U[Browser] --> WEB[Nginx (web)]
  WEB --> API[FastAPI (api)]
  API --> PG[(Postgres + PostGIS)]
  API --> R[Redis]
  W[Celery worker+beat] --> PG
  W --> R
```

Local routes:

- Browser → Web: `http://localhost:3000`
- Web → API: `/api/*`

## Documentation

- **Docs index**: `docs/README.md`
- **Local run (judge path)**: `docs/setup/LOCAL_DEVELOPMENT.md`
- **Provider config**: `docs/setup/PROVIDER_CONFIGURATION.md`
- **Production readiness evidence**: `docs/audits/PRODUCTION_READINESS.md`

## Testing

- Web E2E (Playwright): `apps/web/e2e/`
- API tests (pytest): `backend/tests/`

Latest executed results and limitations live in:

- `docs/testing/TEST_REPORT.md`
- `PROGRESS.md`

This is the recommended layout for the current code. It has not been deployed yet; follow it in a staging account first and check every step.

## Production deployment (OCI)

The live deployment runs on **Oracle Cloud Always Free ARM64**, using Docker Compose + Caddy for HTTPS.
Details and operations: `docs/deployment/OCI_DEPLOYMENT.md`.

## Backend reference notes

The notes below describe API behaviors and limits in detail.

With Docker installed, `docker compose up --build` is configured to start PostGIS-enabled PostgreSQL, Redis, a local S3-compatible object store, the worker, the API at `http://localhost:8000/docs`, and the web client at `http://localhost:8080`. The Compose credentials are strictly for local development. Container startup has not yet been verified in the current environment.

The database image changed from `postgres:16` to `postgis/postgis:16-3.7`. For an existing database, back it up and plan a safe dump and restore before changing images: the image's underlying C library may differ, which can affect existing text indexes. See the [PostGIS image upgrade notes](https://github.com/postgis/docker-postgis). Do not treat an existing data volume as disposable.

For local development, create and activate a Python virtual environment, install `backend/requirements.txt`, then from `backend` run `python -m alembic upgrade head` and `python -m uvicorn app.main:app --reload`. SQLite is used by default; set `DATABASE_URL` for PostgreSQL. Set a stable, secret `JWT_SECRET` to keep development sessions valid across restarts. Production must use its own strong secret, database credentials, and deployment configuration.

Without a Celery worker, outbox events never become in-app notifications. For local development only, start the API with `APP_ENV=development NAGARSUNO_INLINE_OUTBOX=1` to run the existing notification drain inside the API process about every 3 seconds; it is off by default and ignored outside development.

Run `python -m pytest -q` from `backend` for the current tests. They cover draft approval, duplicate submission, citizen isolation, private image upload, dependency routing, token revocation, scoped officer actions, and the disputed-case escalation path. Escalation approval binds a specific dossier version and content hash; edits invalidate approval. Escalations are exportable drafts and are never sent externally.

`GET /api/v1/events/stream` offers an authenticated server-sent notification refresh signal. Send the access token in the `Authorization: Bearer` header using a streaming HTTP client, and fetch `/api/v1/notifications` whenever `notifications.sync` arrives. A sync is sent on every connection and when the latest 100 notifications or their read states change; the event contains no notification details. The connection closes after about one minute, so reconnect and refresh the list. The token and session are rechecked approximately every two seconds. A revoked session produces `session.expired`; when only the access token has expired, the stream closes so the client can reconnect and refresh its token. Delivery can be delayed by the notification worker or by outages, and this is an invalidation signal, not an ordered or replayable event log. The notification list is limited to 100. The web client contains notification-stream handling; end-to-end behavior with the current code has not been retested in a browser. Each connection polls the database; connection limits and production load behavior have not been evaluated.

`GET /api/v1/cases/{id}/events/stream` streams the latest 100 recorded timeline entries as `case.activity` events. Each contains a stable event ID, original timeline type, case and optional subject reference, timestamp and schema version; event details remain available from the authorized timeline endpoint. The citizen, an assigned officer or an administrator may connect. Session validity and case access are rechecked on each poll; lost access produces `access.revoked`. Reconnecting replays the latest 100 entries, so clients should deduplicate by event ID and fetch the timeline to reconcile any missed history. The stream does not guarantee a complete ordered replay, particularly when more than 100 entries arrive between polls or while disconnected. It closes after about one minute. This covers existing case timeline types, not every event type requested in the specification.

To create local demo accounts after migrating, set `DEMO_PASSWORD` to a password of at least 12 characters in your environment, then run `python -m app.seed_demo` from `backend`. This explicitly creates `demo-citizen@nagarsuno.local`, `demo-officer@nagarsuno.local` and `demo-admin@nagarsuno.local` if absent, using that password. Existing accounts are never overwritten. Do not expose these accounts publicly; demo seeding refuses non-development mode.

JPEG/PNG evidence is decoded and stripped of metadata. By default, its bytes are stored in the application database; existing database images are not automatically migrated. Set `NAGARSUNO_EVIDENCE_STORAGE=s3` to store new citizen and officer images in an S3-compatible bucket. Configure the same explicit `NAGARSUNO_S3_ENDPOINT`, `NAGARSUNO_S3_BUCKET`, `NAGARSUNO_S3_ACCESS_KEY`, and `NAGARSUNO_S3_SECRET_KEY` on the API and worker; `NAGARSUNO_S3_REGION` is optional. HTTPS is required outside development. Provision a private bucket and appropriate access controls: the bootstrap command does not check or change existing bucket policies. Changing the endpoint or bucket makes previously stored objects unavailable until the original configuration is restored or data is migrated. Images remain accessible through authorized application endpoints rather than public object URLs; missing or corrupt objects return an error. Upload retries can produce duplicates.

Deleting a citizen image removes its application record immediately. For an object-store image, the response identifies a pending storage deletion; poll `GET /api/v1/storage-deletions/{id}` and run Celery Beat and a worker to process it. Abandoned staged uploads are eligible for cleanup after an hour, and deletion is repeated after at least 15 minutes before it is marked complete. Completion records successful deletion requests, not erasure from versions, replicas, backups, downloaded copies, or a very late in-flight upload. There is no automated reconciliation of active metadata with bucket contents; operators must account for orphaned or missing objects and their retention policies. The pinned MinIO release in Compose is an unmaintained AGPL-licensed local demonstration component, not a production recommendation. Back up the object-store volume and database together.

The default keyless image assessment checks dimensions only and explicitly does not classify the image.

Optional Gemini image assessment requires `GEMINI_API_KEY` and a compatible model ID in `GEMINI_VISION_MODEL`. Nothing is sent to Google on startup or on the default keyless path. To request live analysis, the evidence owner must first grant `EXTERNAL_IMAGE_PROCESSING` consent and then call the analysis endpoint with `{"provider":"gemini","share_with_google":true}`. The sanitized image is transmitted to Google; the user is responsible for reviewing its contents. Outputs are unverified suggestions without calibrated confidence, and provider failures return a labeled keyless fallback. Revocation cannot recall a request already sent. Provider behavior has only been tested with mocked HTTP responses, not a live key or model.

For background image processing, send that provider choice to `POST /api/v1/evidence/{id}/analysis-jobs` with an `Idempotency-Key` header, then poll `GET /api/v1/jobs/{job_id}`. Queued jobs can be cancelled through `/api/v1/jobs/{job_id}/cancel`; an in-flight provider request cannot be recalled. A successful job points to its assessment through `result_reference`, retrievable at `/api/v1/evidence/{evidence_id}/assessments/{assessment_id}`. `SUCCEEDED` can contain a keyless fallback when the provider failed, so inspect the assessment's provider and limitations. If a worker stops during a request, the job is marked `UNKNOWN` after the stale threshold and is not automatically repeated; a new job would be a separate, potentially chargeable request. The older synchronous analysis endpoint remains available.

The English text intake uses a bounded LangGraph validation and routing graph. Conversation messages, collected fields and the resulting draft reference are stored in the application database and can be retrieved after reconnecting. Clarification prompts also use a checkpointed LangGraph interruption; the checkpoint contains workflow position and prompt metadata, not the citizen's answer. If a checkpoint advances but the application transaction fails, the next answer rebuilds the checkpoint from the authoritative conversation state. During that recovery window the conversation response's `clarification` may be null. Optional approval-workflow endpoints use a separate checkpointed LangGraph interrupt, enforce ownership and recheck the current draft version. SQLite recovery and replay, PostgreSQL 18 checkpoint reads from a separate interpreter and clarification recovery after an injected domain-commit failure have been tested. The legacy explicit draft-confirm endpoint also remains available. The clarification and approval graphs are not yet one end-to-end workflow; multilingual understanding and voice recognition remain incomplete. Draft updates and submission use row locks on PostgreSQL; SQLite does not provide equivalent row-level locking and is intended only for local development.

The text-message API requires an `Idempotency-Key` header and JSON containing `content` and `expected_revision`. Read the current top-level `revision` from the conversation, send it as `expected_revision`, and use a fresh key for each new answer. Retry an uncertain request with exactly the same key, content and revision; the server returns the original committed result. Reusing a key for different input or sending a new answer against an old revision returns HTTP 409. Reload after a conflict. The key is scoped to the conversation and replay still requires ownership and current conversation-storage consent. This is a breaking change for earlier text clients; apply migration 019 before using it. SQLite does not provide PostgreSQL's row-locking guarantees for concurrent requests.

Local SQLite approval checkpoints default to `backend/langgraph-checkpoints.db` when run from the backend directory. For PostgreSQL, `python -m app.checkpoints` initializes the separate `langgraph` schema before starting the API; the Docker command runs this after application migrations. The database account needs schema-creation permissions for this initialization. Initialization was tested against an isolated PostgreSQL 18 instance; the Compose PostgreSQL 16 container has not been tested.

To run the opt-in PostgreSQL checks, point both `DATABASE_URL` and `TEST_POSTGRES_URL` to the same dedicated disposable PostgreSQL database, run the migrations and checkpoint initialization, then run `python -m pytest -q tests/test_postgres_integration.py`. PostgreSQL must have PostGIS available and the migration account must be allowed to create the extension. These tests create synthetic records and do not clean them up; never point them at a real user's database.

Read `/api/v1/privacy/policy` before recording a consent decision at `/api/v1/users/me/consents`. Creating a text conversation and adding messages require `CONVERSATION_STORAGE` consent. Withdrawing it stops future messages but does not remove existing conversations. Optional personal memory has separate consent; withdrawing it removes optional memory from the active database, not complaint history or backups. Expired optional memory is hidden immediately and scheduled for deletion from the active database hourly when Celery Beat and a worker are running; deletion can be delayed by outages and does not remove backups. Preferred language and communication settings are stored separately; selecting a preference does not mean that voice or non-English intake has been implemented.

Authenticated users can inspect selected data via `GET /api/v1/users/me/data-export`, which lists the available sections and their limitations. Fetch a section at `/api/v1/users/me/data-export/{section}`, following `next_cursor` until it is null. The default page size is 50 and the maximum is 100. The pages are live owner-scoped views, not a consistent snapshot; concurrent inserts or changes can be missed between pages. Images are not embedded in the response: the evidence section supplies an authenticated content URL for each currently stored citizen image. Password and session secrets, checkpoint data, backups, deleted records and some operational or officer-uploaded data are excluded. This is not a complete archive. Full account deletion and backup erasure are not implemented.

An authenticated owner can delete a conversation with `DELETE /api/v1/conversations/{id}` even after withdrawing conversation-storage consent. The operation removes the conversation, messages, text-turn results, simulated voice sessions and their turn results from the active application database, while preserving any resulting complaint draft and case. It returns a deletion job ID and `PENDING` until the conversation's intake checkpoint threads have been removed. Poll `GET /api/v1/conversation-deletions/{job_id}`; `POST /api/v1/conversation-deletions/{job_id}/retry` retries cleanup, and Celery Beat also schedules it when the worker is running. The status includes an attempt count and a generic error code if cleanup failed; failed jobs rotate behind untried jobs. Repeating the deletion returns the same job. The API and worker must point to the same checkpoint store; SQLite deployments must configure the same `CHECKPOINT_SQLITE_PATH`. Migrations 025 and 026 are required. This does not delete complaint contents, approval checkpoints, backups, previously exported copies or data already sent to external providers. Cleanup may remain pending if the checkpoint store or worker is unavailable; a small deletion-job record remains for status and retry.

For the keyless voice simulation, create an authenticated conversation after granting storage consent, then start `/api/v1/voice/sessions` with that conversation ID. Send typed transcript turns to `/api/v1/voice/sessions/{id}/turns` with a UUID `turn_id` and the conversation's current `expected_revision`. Partial turns do not advance intake. Retry a final turn with the same ID, transcript and expected revision to retrieve its previous result; a new turn with a stale revision receives HTTP 409. Text and simulated voice share the same revision. Migration 020 is required and this revision field is a breaking change for earlier voice clients. Older stored voice turns have no recorded expected revision, so their replay checks the transcript only and cannot verify the original revision. `/api/v1/voice/demo-scenarios` provides a sample. Simulation does not access a microphone or transcribe audio; `/api/v1/voice/capabilities` reports live speech as unavailable.

Drafts can optionally contain coordinates, their source and uncertainty. Nearby-issue suggestions use distance and category as simple signals; they never merge reports or establish recurrence. Citizens can discover their own reports and explicitly public issue summaries. Other people's public locations are rounded to a coarse grid before distances are returned, which can omit genuinely nearby reports. Private descriptions, addresses and exact coordinates are not included in these summaries. PostgreSQL uses a PostGIS geography index and `ST_DWithin` to select candidates; SQLite uses a bounded fallback. Verified jurisdiction matching and production-scale performance remain unimplemented or untested.

Authenticated clients can retrieve explicitly public, mapped reports as a GeoJSON FeatureCollection from `GET /api/v1/issues/geojson`. Coordinates are returned in longitude, latitude order, rounded to a 0.01-degree grid, with at least 1,000 metres of stated uncertainty. No addresses or complaint descriptions are included. Use `limit` (1–100, default 50) and follow `next_cursor` for further pages. Pages are live views and can miss concurrent changes; the points do not establish exact locations or verified jurisdiction. The web map contains a client for this endpoint; the current integration has not been retested in a browser.

Routing uses the versioned demonstration configuration in `backend/app/data/routing_rules.json`. Draft previews and submitted cases retain the rule hash, candidate reasons and dependencies. These are synthetic suggestions: jurisdictions and actual authorities are not verified, and simple matching can misunderstand negation. If the rule configuration changes, affected unsubmitted drafts must be edited and reviewed again before approval or submission. Migration 015 invalidates previous unsubmitted approvals that lacked a routing snapshot; previously submitted cases are preserved.

Login issues a 15-minute access token and a rotating opaque refresh token with a seven-day session lifetime. Refresh tokens are stored as hashes; logout revokes the current session. Clients must protect both tokens and send refresh tokens in the request body to `/api/v1/auth/refresh`. Login attempts are limited per directly connected client address using database records. This basic limiter is not an atomic distributed rate limiter, does not yet cover registration or refresh, and requires trusted proxy configuration before deployment behind a reverse proxy.

Assigned officers can attach sanitized images to their tasks and reference them in official responses. Resolution assessments record whether task work, evidence and unfinished or blocked responsibilities were present at assessment time. New versioned snapshots are added for officer responses, task actions and citizen feedback; previous snapshots remain available in the case resolution history. Case detail and current resolution expose separate lifecycle, administrative response, evidence, citizen-verification and escalation dimensions. `RESPONSE_RECORDED` only means a response exists; it does not classify its content or prove an administrative closure. An attached image is labeled partial evidence and is not proof of repair. Citizen confirmation records the citizen's report, not independent physical verification. The escalation dimension can show `EXPORT_PREPARED` for the currently approved dossier version; that records preparation by the server, not successful receipt or submission. Migration 021 backfills the new stored dimensions from existing statuses and records. Comprehensive reassessment triggers, a complete state machine, full intake workflow integration, live voice, comprehensive security and frontend integration remain incomplete. The current application is not production-ready: production requires an external abuse-control layer, secure token storage, HTTPS, operational testing, and a broader security review.

After an official response exists, uploading a work photograph creates a new resolution snapshot and invalidates feedback against an older assessment version. `checks_at_assessment.work_evidence_ids` lists work photographs available at that time; `evidence_ids` separately lists photographs the officer explicitly attached to the response. An available photograph is not automatically treated as response evidence or proof of repair. Uploads to closed or cancelled cases are rejected. Earlier snapshots remain unchanged and may not include the new work-evidence field.

Creating an escalation now requires a case-scoped `Idempotency-Key` header and migration 023. Retrying the same key returns the same dossier's current version, which may have been edited since creation; a different key while an escalation is already drafted is rejected. Preparing an approved text export writes an audit record containing the version and content hash. Earlier exports were not recorded, and preparing a response does not prove that a client received it or sent it to an authority. Editing a dossier invalidates approval and its previous export state for the new version.

Migration 024 adds `GET /api/v1/escalations/{id}/export.json`. New dossier previews include a `source_manifest` of case-scoped record IDs captured when the draft was created. Review both the text and manifest: the server's `content_hash` covers both using canonical JSON. Approval applies to that exact version and hash. JSON, text and PDF exports require the same approval and record the format prepared. A text edit clears the manifest as well as approval, so removed references cannot reappear in JSON; the edited version's hash covers text alone. Legacy dossiers keep their existing text-only hash and have a null manifest. The manifest is an ID inventory, not a claim that every narrative statement has been verified against its sources; records may change after the snapshot. Comprehensive structured, fact-level citations remain unimplemented.

`GET /api/v1/escalations/{id}/export.pdf` renders the approved text using Chromium and embedded Noto fonts. The server checks that PDFium can recover the text after Unicode normalization and ignoring whitespace; if not, or if a character is outside the bundled font coverage, the request fails with HTTP 422 instead of silently dropping it. This check does not guarantee correct rendering or copy behavior in every PDF viewer. Representative Hindi, Kannada, Tamil, Telugu and Malayalam samples and multi-page output were tested locally, but native-speaker review and all possible scripts have not been verified. Install Chrome, Edge or Chromium locally, or set `NAGARSUNO_CHROMIUM_PATH` to its executable; a missing or failed renderer returns HTTP 503. Rendering uses temporary local files which are normally removed after each request, but an abrupt process or host failure may leave them behind. Docker is configured to install Chromium but has not been tested; its root-run browser currently uses `--no-sandbox` and requires appropriate container isolation. Large dossiers over 200,000 characters are rejected for PDF. The PDF is prepared locally and is not sent to an authority.

The bundled [Noto fonts](https://github.com/notofonts/noto-fonts) are distributed under the SIL Open Font License; the full license is in `backend/app/fonts/LICENSE-Noto.txt`.

To confirm or dispute a resolution, first retrieve `/api/v1/cases/{id}/resolution` and review its `version`. Include that value as `assessment_version` with the comment when posting to `/api/v1/cases/{id}/feedback` or `/api/v1/cases/{id}/dispute`. A changed assessment returns HTTP 409; reload it before deciding. This required field is a breaking change for earlier clients. New decisions are linked to the reviewed assessment and can be read at `GET /api/v1/cases/{id}/feedback` by the citizen or an authorized officer. Migration 022 adds the record; older feedback remains in the case timeline, but is not retroactively linked to a particular assessment because that relationship was not recorded.

Case creation writes a `case.created` outbox record in the same database transaction as the case and tasks. Recording an officer response also writes a `resolution.verification.requested` event in the same transaction as the response and assessment. Assignment, task completion, unblocking a dependent task, citizen dispute, citizen confirmation, and escalation draft, approval, and export preparation write their own outbox events in those same transactions. A Celery task periodically consumes these events and writes an in-app notification in the same transaction as the processed marker. The database enforces one notification per event. The recipient is the user stored on the event, or the case owner when an older event has no recipient. Assignment and task updates notify the case owner. Assignment, unblocking, dispute, confirmation, and escalation notify the officers assigned at that moment; a case with no assigned officer produces no officer notification. Messages do not include the complaint text. Response notifications direct citizens to the latest case status, since the assessment may have changed before delivery. `/api/v1/notifications` lists the signed-in user's notifications; `/api/v1/notifications/{id}/read` marks one read. These notifications do not send email, messages or reports to an authority. Missing cases and missing recipients are retained with a failure code. Conversation, evidence-analysis, recurrence, provider, and external-submission events are not produced yet. `/api/v1/system/capabilities` lists the notification types the consumer currently delivers.

Officer clients can send `Idempotency-Key` when posting an official response. A retry with the same key, text and evidence IDs returns the original response and assessment without creating another response or notification; a changed request with that key returns HTTP 409. Keys are scoped to the case and officer, and replay still requires current assignment. The returned assessment is the original snapshot, so fetch the case resolution for current status. Evidence-ID order does not affect the match. Migration 028 adds the required fields. The header is optional for compatibility with existing clients, including the current web client; requests without it can still create duplicates when retried.

The Compose configuration includes Redis and a single Celery worker with an embedded scheduler for the local prototype. Run only one embedded scheduler; use a separately managed single scheduler in a scaled deployment. A real Celery worker and separate scheduler have processed a notification and keyless image job against PostgreSQL 18 and Valkey, a Redis-compatible broker. The test used Celery's solo pool on Windows; the actual Redis container and Docker worker configuration have not been tested.

The opt-in `tests/test_broker_integration.py` starts a worker and scheduler and creates synthetic database and broker records. Run it only against disposable infrastructure: set `DATABASE_URL` and `TEST_POSTGRES_URL` to the same dedicated PostgreSQL database, and set `CELERY_BROKER_URL` and `TEST_BROKER_URL` to the same dedicated broker. Apply migrations and initialize checkpoints before running `python -m pytest -q tests/test_broker_integration.py`. The test does not clean up its synthetic database records.
