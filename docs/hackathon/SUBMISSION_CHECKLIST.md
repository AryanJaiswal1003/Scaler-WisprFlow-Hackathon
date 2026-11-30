# Hackathon submission checklist (evidence-backed)

## Repository and reproducibility

- [ ] GitHub repository is public.
  - Evidence: GitHub repo URL renders without auth: `https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon`
- [ ] Repository can be cloned without authentication.
  - Evidence: (to be recorded from clean-room clone)
- [x] Root `docker-compose.yml` exists.
  - Evidence: `docker-compose.yml` at repo root.
- [ ] One-command startup works with no `.env` file.
  - Evidence: clean-room run of `docker compose up --build` (CI + VM validation).
- [x] Frontend port is explicitly exposed.
  - Evidence: `web` maps `3000:80` in `docker-compose.yml`.
- [ ] Opening the documented port shows NagarSuno (not a default server page).
  - Evidence: clean-room browser screenshot of `http://localhost:3000`.

## Zero-secret startup

- [x] No provider API keys are required for startup.
  - Evidence: provider env vars in `.env.example` default empty; runtime capability endpoints report “not configured”.
- [x] Missing providers do not crash the app.
  - Evidence: `/api/v1/voice/capabilities` returns a structured “not configured” response on OCI when keys are absent.
- [x] `.env.example` contains safe placeholders.
  - Evidence: `.env.example` committed; contains no secrets.
- [x] `.env` is ignored by git.
  - Evidence: `.gitignore` includes `.env` and `.env.*` with `!.env.example`.

## Original work requirement

- [x] >= 300 lines of original code.
  - Evidence: `docs/hackathon/ORIGINAL_CONTRIBUTIONS.md` (git numstat since initial commit).

## Security and hygiene

- [ ] No secrets exposed in repository history.
  - Evidence: CI gitleaks run (and local scan notes).
- [x] Demo accounts are isolated (no shared demo identity leak).
  - Evidence: `scripts/prod_audit_security.py` output on OCI.

## Production deployment (optional but provided)

- [x] Public HTTPS deployment is reachable.
  - Evidence: `https://129.159.236.63.nip.io` returns 200.
- [x] Capability endpoint reachable.
  - Evidence: `https://129.159.236.63.nip.io/api/v1/system/capabilities`.

## Remaining items to complete before submission

- [ ] Clean-room clone + docker compose boot verification (no Docker available on this Windows agent machine; will be validated via CI and OCI VM).
- [ ] Upload real screenshots to `docs/assets/screenshots/` and link them from `README.md`.
- [ ] Verify GitHub Actions run is green on the pushed commit.

