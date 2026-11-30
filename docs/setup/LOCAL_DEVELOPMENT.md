# Local development (judge path first)

## Docker Compose (recommended / hackathon judging)

From the repository root:

```bash
docker compose up --build
```

Open:

- `http://localhost:3000`

Key points:

- **No `.env` file is required**. `docker-compose.yml` has safe defaults.
- Evidence is stored in **PostgreSQL (database-backed)** by default (`NAGARSUNO_EVIDENCE_STORAGE=database`).
- Optional providers (Deepgram, Wispr Flow, Sarvam, Gemini, Azure, Foundry) are **disabled** unless you set env vars (see `docs/setup/PROVIDER_CONFIGURATION.md`).

API (local, for debugging/testing):

- `http://127.0.0.1:8000/openapi.json` (API is bound to localhost only)

## Non-Docker development (optional)

If you want to run services directly (Python/Node on your host), use this as a starting point and expect platform-specific setup:

- Backend: `backend/`
- Frontend: `apps/web/`

The repository is judged on the Docker Compose path above; direct-host setup is not required for hackathon evaluation.
