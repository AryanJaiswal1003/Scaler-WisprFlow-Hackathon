# Frontend handoff

The application lives in `apps/web`. It is a Vite React client for the existing FastAPI API. There is no second business-state machine in the browser.

## Run it

From `backend`, with the project virtualenv:

```
$env:JWT_SECRET="development-only-change-before-deployment"
$env:APP_ENV="development"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Apply migrations on that database first: `.\.venv\Scripts\python.exe -m alembic upgrade head`.

From `apps/web`: `npm install`, then `npm run dev`. Open `http://127.0.0.1:5173/`. The Vite server proxies `/api` and `/health` to `127.0.0.1:8000`.

Development demo entry is `POST /api/v1/auth/demo` with `{"persona":"citizen"|"officer"|"admin"}`. The buttons call that endpoint. They do not embed a password. One demo login creates the citizen, officer, and administrator accounts when they are missing. The endpoint is `404` when `APP_ENV` is not `development`.

## What the interface owns

Presentation, draft editing before save, the voice-session presentation state, and idempotency keys remembered in `sessionStorage` under `nagarsuno.operations`. Access tokens stay in memory. The refresh token is in `sessionStorage` key `nagarsuno.refresh`.

Complaint category, routing, task eligibility, resolution dimensions, and escalation approval stay on the server.

## Checks

```
npx tsc --noEmit
npx vitest run
npx vite build
```

On 27 Nov 2026, `tsc --noEmit` passed, Vitest passed 2 tests in `src/services/keys.test.ts`, and `npx vite build` finished in 21s. The app chunk is about 640 kB minified and MapLibre is a separate chunk of about 942 kB. See `FRONTEND_BUILD_REPORT.md` for the browser journey.

## Limits

No live microphone path. Voice simulation posts canonical turns and shows `audio_processed: false`. When the service reports an event stream, the signed-in shell refreshes notices from it and an open complaint refreshes from its case stream. The map plots the signed-in user's coordinates and, when the service enables it, coarse public reports. Tiles use the OpenFreeMap style when the browser can load it. Department names are the simulated names returned by the API.
