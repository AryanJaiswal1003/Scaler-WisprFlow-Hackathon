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

The report flow is voice first. "Tap and speak" listens, sends the words after a short
pause, and Sahayak answers out loud and listens again. At review it asks to use the phone's
location and then whether to send; a spoken "yes" after the read-back is the citizen's
approval.

- Listening: Deepgram or Wispr Flow when their keys are set, otherwise the browser's own
  recognition in en-IN, hi-IN or kn-IN. In Chrome that sends audio to Google, and the UI
  says so. Brave and some privacy browsers have no working speech service; the app detects
  the failure and asks people to use Chrome or type.
- Wispr Flow: put `WISPR_FLOW_API_KEY=fl-...` in `backend/.env` (git-ignored; the API does
  not read it by itself, so start uvicorn after `set -a; source .env; set +a`). If Deepgram is
  also set, add `VOICE_TRANSCRIPTION_PROVIDER=wispr_flow`. Each recording is sent with the
  report's language (`["hi", "en"]` for Hindi, `["kn", "en"]` for Kannada, `["en"]` for
  English); `WISPR_FLOW_LANGUAGES` applies only when no language is known. Wispr Flow accepts
  only 16 kHz WAV, so the browser converts its WebM/MP4 recording before upload, and the API
  refuses other audio for Wispr Flow with 415. Hindi and Kannada are not named in Wispr Flow's
  public docs ("100+ languages"), so check them with a real recording.
- Speaking: the phone's own voice for the language. If the phone has none (common for
  Kannada) and `SARVAM_API_KEY` is set, the API reads the text with Sarvam
  (`POST /api/v1/voice/synthesize`, needs EXTERNAL_SPEECH_PROCESSING consent). Without
  either, the report screen says the phone has no voice for the language.
- Real-phone check: `docs/VOICE_DEVICE_TEST.md`.
- Language review: `npx tsx scripts/export-translations.ts` (in `apps/web`) writes
  `docs/translation-review.csv` with English, Hindi and Kannada side by side for a native
  speaker.

## Same problem, another photo

On the review screen, once the report has a map pin, the app asks the server for an earlier
report that is probably the same problem: the same kind, still open, within
`SAME_REPORT_RADIUS_M` (150 m) and with a photo fingerprint at least
`SAME_REPORT_PHOTO_SIMILARITY` (0.85) alike, or, when there are no photos, words at least
`SAME_REPORT_TEXT_SIMILARITY` alike. Sahayak then asks "Has someone reported this already?"
on screen and aloud. "Yes" sends the complaint with `same_as_issue_id`, which records a
confirmed link (`issue.linked`) to the earlier report and tells its owner; the reports are
not merged. "No" sends it on its own.

- Photo fingerprints come from Azure AI Vision (`AZURE_AI_VISION_ENDPOINT`,
  `AZURE_AI_VISION_API_KEY`). Without them nothing is offered.
- A person's photo is fingerprinted only with their EXTERNAL_IMAGE_PROCESSING consent; the
  review screen asks for it in one tap when a photo is attached.
- Another citizen's report is considered only if it is public, and only through the
  fingerprint stored when they checked their own report. Their photo, place and distance
  are never returned; distance is measured on the server.
- 0.85 is a starting value. Calibrate it with real pairs (same pothole from two angles,
  two different potholes) before relying on it.

## Environment safety

`APP_ENV` must be set to exactly `development` for demo login, the inline outbox and other local conveniences. If it is missing or misspelled the API behaves as production: demo login returns 404 and `JWT_SECRET` must be a strong value.
