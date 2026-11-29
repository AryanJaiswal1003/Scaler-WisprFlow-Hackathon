# Running NagarSuno locally (no Docker)

Tested on macOS with Python 3.12 (3.14 lacks wheels for some dependencies) and Node 26.

```bash
# Backend
cd backend
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
export APP_ENV=development JWT_SECRET=<any-long-local-secret> DATABASE_URL=sqlite:///./nagarsuno.db CHECKPOINT_SQLITE_PATH=./langgraph-checkpoints.db
.venv/bin/python -m alembic upgrade head
DEMO_PASSWORD=<12+ chars> .venv/bin/python -m app.seed_demo
# NAGARSUNO_INLINE_OUTBOX=1 delivers in-app notifications without Redis/Celery (development only)
NAGARSUNO_INLINE_OUTBOX=1 .venv/bin/python -m uvicorn app.main:app --port 8000

# Frontend (second terminal)
cd apps/web && npm ci && npx vite --port 5173
```

Open http://127.0.0.1:5173 and use "Enter as a citizen" / "Enter as an officer".

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q          # unit + API tests
backend/.venv/bin/python artifacts/live_e2e_smoke.py  # live API lifecycle against :8000
cd apps/web && npx vitest run                         # frontend unit tests
# Browser end-to-end against the running stack. If Playwright cannot download
# its own Chromium, point it at any installed Chromium-based browser:
NAGARSUNO_PLAYWRIGHT_EXECUTABLE="/Applications/Brave Browser.app/Contents/MacOS/Brave Browser" npx playwright test
```

## Voice

Without a server speech provider (Deepgram / Wispr Flow keys), the Speak button uses the
browser's own speech recognition in en-IN, hi-IN or kn-IN. In Chrome-based browsers that
sends audio to Google; the UI says so under the composer. Every assistant question also has a
"Listen" button that reads it aloud with the device voice.

## Environment safety

`APP_ENV` must be set to exactly `development` for demo login, the inline outbox and other local conveniences. If it is missing or misspelled the API behaves as production: demo login returns 404 and `JWT_SECRET` must be a strong value.
