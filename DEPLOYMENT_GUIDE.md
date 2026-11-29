# NagarSuno Deployment Guide

Status: static/native validation only. Docker execution is blocked in the current environment because the `docker` command is unavailable.

Last updated: 2026-11-29

## Current Deployment Posture

NagarSuno is not production-ready. The current deployment materials support local development and hackathon demonstration with explicitly labelled simulated integrations.

Do not expose the current stack publicly without a security review, HTTPS, production secrets, trusted proxy configuration, real infrastructure validation and operational monitoring.

## Native Development Setup

### Backend

```powershell
cd d:\Scaler-WisprFlow-Hackathon\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m alembic upgrade head
python -m app.checkpoints
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

SQLite is used by default. For PostgreSQL, set `DATABASE_URL` before running migrations and checkpoint initialization.

Use a stable `JWT_SECRET` for any demo where sessions must survive backend restart. Outside development, `JWT_SECRET` must be strong and non-default.

### Web

```powershell
cd d:\Scaler-WisprFlow-Hackathon\apps\web
npm ci
npm run build
npm run dev -- --host 127.0.0.1 --port 5173
```

### Copilot Runtime

```powershell
cd d:\Scaler-WisprFlow-Hackathon\apps\web
npm run dev:copilot
```

The RTI AG-UI browser test expects the Copilot runtime to be reachable at `http://127.0.0.1:8200`.

## Environment Variables

The root `.env.example` lists provider variables without secrets.

Key groups:

- Speech: `DEEPGRAM_API_KEY`, `DEEPGRAM_MODEL`, `DEEPGRAM_LANGUAGE`, `WISPR_FLOW_API_KEY`, `WISPR_FLOW_BASE_URL`, `WISPR_FLOW_LANGUAGES`, `WISPR_FLOW_TIMEOUT_SECONDS`, `WISPR_FLOW_TOKEN_DURATION_SECONDS`, `VOICE_TRANSCRIPTION_PROVIDER`.
- Vision: `GEMINI_API_KEY`, `GEMINI_VISION_MODEL`, Azure semantic matching variables.
- External escalation connector: `NAGARSUNO_ESCALATION_SUBMISSION_URL`, `NAGARSUNO_ESCALATION_SUBMISSION_TOKEN`.
- Storage: `NAGARSUNO_EVIDENCE_STORAGE`, `NAGARSUNO_S3_ENDPOINT`, `NAGARSUNO_S3_BUCKET`, `NAGARSUNO_S3_ACCESS_KEY`, `NAGARSUNO_S3_SECRET_KEY`, optional `NAGARSUNO_S3_REGION`.
- Database/worker: `DATABASE_URL`, `CELERY_BROKER_URL`, checkpoint-related settings from backend docs.

Never commit real API keys, citizen data, object-store secrets or production JWT secrets.

## Static Docker Review

### `backend/Dockerfile`

Observed behavior:

- Base image: `python:3.12-slim`.
- Installs Chromium for PDF rendering.
- Builds from the repository root through Compose so repo-level `datasets/` fixtures are available in the image.
- Installs `backend/requirements.txt`.
- Copies `app`, `migrations` and `alembic.ini`.
- Copies `datasets` for map defaults and RTI portal fixtures.
- Startup command runs `alembic upgrade head`, initializes checkpoints with `python -m app.checkpoints`, then starts Uvicorn on `0.0.0.0:8000`.

Risks / notes:

- The container runs as root by default. This is acceptable only for local prototype validation; production should use a non-root user and review Chromium sandboxing.
- Migrations run on API startup. This is convenient for local demo, but production should run migrations as a controlled deployment step.
- Chromium is installed in the backend image for PDF export; keep PDF rendering isolated and resource-limited in production.
- Docker execution is still unverified here; run a container smoke for `/api/v1/system/capabilities` because that endpoint exercises the copied fixture files.

### `apps/web/Dockerfile`

Observed behavior:

- Build stage: `node:22-alpine`, `npm ci`, `npm run build`.
- Runtime stage: `nginx:1.27-alpine`.
- Serves built `dist` through `apps/web/nginx.conf`.

Risks / notes:

- Runtime image is static and does not include Node dependencies.
- API base URL behavior depends on frontend runtime configuration/code; verify against the intended deployment origin.

### `docker-compose.yml`

Observed services:

- `database`: PostGIS `postgis/postgis:16-3.7`.
- `redis`: Redis 7.
- `objectstore`: MinIO demonstration object store.
- `storage-init`: creates/configures local object bucket.
- `api`: backend app on `127.0.0.1:8000`.
- `web`: nginx static site on `127.0.0.1:8080`.
- `worker`: Celery worker with embedded beat scheduler.
- Backend-image services (`api`, `worker`, `storage-init`) use root build context with `backend/Dockerfile`; root `.dockerignore` excludes large local artifacts and web dependencies while keeping `datasets/`.

Risks / notes:

- Compose credentials are development-only and must not be reused in production.
- MinIO image is for local demonstration, not a production recommendation.
- Worker uses an embedded scheduler; run only one scheduler in scaled deployments.
- Docker networking/service health has not been executed in this environment.
- Compose now passes Wispr Flow env vars through both API and worker, but live Wispr execution is still unverified.

## Docker Validation Commands For A Docker-Enabled Environment

Run these from the repository root on a machine with Docker/Compose installed:

```powershell
docker --version
docker compose config
docker compose build
docker compose up --detach
docker compose ps
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health/ready
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8080
docker compose logs --no-color api
docker compose logs --no-color worker
docker compose down
```

If running provider tests, use only approved test credentials and disposable infrastructure. Do not point test commands at real citizen data or a real government submission endpoint.

## Current Validation Evidence

- Docker unavailable locally: `docker --version` failed with command-not-recognized.
- Native backend full default suite passed: `123 passed, 19 skipped, 17 warnings`.
- Native full Chrome browser suite passed: `12 passed, 2 skipped`.
- Vite production build passed with existing large-chunk warning.

## Current Blockers

- Docker/Compose cannot be executed in this environment.
- PostgreSQL/PostGIS, Redis/Celery worker and S3 live Compose behavior are unverified.
- Live Deepgram/Wispr/Gemini/external submission require approved credentials and guarded tests.

## Production Hardening Checklist

- Use production-grade secrets and secret storage.
- Serve only over HTTPS.
- Configure trusted proxy headers before relying on client IPs.
- Use a production database with backups and migration runbooks.
- Use private object storage with lifecycle and reconciliation procedures.
- Run workers and schedulers as separate managed processes.
- Add structured logs and monitoring with sensitive-data redaction.
- Validate rate limiting and abuse controls outside the local prototype.
- Run a security review before public exposure.
