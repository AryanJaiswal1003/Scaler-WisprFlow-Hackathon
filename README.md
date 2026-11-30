# NagarSuno

NagarSuno is a voice-first civic grievance prototype: citizens can report issues (potholes, garbage, broken streetlights, leaks) in **English, Hindi or Kannada**, attach evidence, and track status. Officers see assigned work, record actions, and submit updates.

This is a **hackathon demo**. Routing/authorities/escalation connectors are simulated unless explicitly configured. NagarSuno does **not** send complaints to real government departments by default.

## Live deployment and repository

- **Live app (OCI)**: `https://129.159.236.63.nip.io`
- **API capabilities**: `https://129.159.236.63.nip.io/api/v1/system/capabilities`
- **OpenAPI schema**: `https://129.159.236.63.nip.io/openapi.json`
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

Important:

- **No `.env` file is required.**
- **No API keys are required to boot** and reach the main UI.
- Provider-backed features show “not configured” (no fake model outputs).

## Feature availability (verified)

| Feature | Without API keys | With providers configured | Verification |
|---|---|---|---|
| Web UI loads | Yes | Yes | Verified on OCI |
| Demo citizen/officer login | Yes | Yes | Verified on OCI (fresh isolated demo users per login) |
| Text complaint intake (conversation) | Yes | Yes | Verified on OCI |
| Evidence upload + download | Yes (DB-backed) | Yes | Verified on OCI |
| Image assessment | Keyless fallback only | Gemini / Azure optional | Verified: capability detection; live calls require keys |
| Live server speech-to-text | No | Deepgram / Wispr Flow | Verified: runtime reports “not configured” without keys |
| Server text-to-speech | No | Sarvam | Verified: runtime reports “not configured” without keys |
| External escalation submission | No | Configured HTTPS endpoint | Verified: disabled unless env is set |

## System architecture

### Local (root `docker-compose.yml`)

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

### Production (OCI)

```mermaid
flowchart LR
  U[Browser] --> C[Caddy (TLS)]
  C --> WEB[Nginx (web)]
  C --> API[FastAPI (api)]
  API --> PG[(Postgres + PostGIS)]
  API --> R[Redis]
  W[Celery worker+beat] --> PG
  W --> R
```

Production routes:

- Browser → Caddy: HTTPS

## Documentation

- **Docs index**: `docs/README.md`
- **Local run (judge path)**: `docs/setup/LOCAL_DEVELOPMENT.md`
- **Provider config**: `docs/setup/PROVIDER_CONFIGURATION.md`
- **Production readiness evidence**: `docs/audits/PRODUCTION_READINESS.md`
- **Hackathon checklist**: `docs/hackathon/SUBMISSION_CHECKLIST.md`

## Tests

- Backend tests: `backend/tests/`
- Web e2e: `apps/web/e2e/`
- Latest executed results: `docs/testing/TEST_REPORT.md` and `PROGRESS.md`

