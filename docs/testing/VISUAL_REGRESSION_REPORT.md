## Visual regression report (Playwright)

### Scope

- **Dependency card layout regression** (the “Who may need to act — What has to happen first” section)
  - **spec**: `apps/web/e2e/visual-dependency-cards.spec.ts`
  - **languages**: English (en), Hindi (hi), Kannada (kn)
  - **viewports**: 360×844, 1024×768, 1440×900
  - **assertions**:
    - screenshot diff on the dependency-card section
    - layout checks for header overlap + minimum readable card/title sizing

### Baselines

- **Playwright snapshot baselines**: `apps/web/e2e/visual-dependency-cards.spec.ts-snapshots/`
- **Curated copies for audit**: `docs/assets/screenshots/complaints/dependencies/`

### How to run (production)

- Set:
  - `NAGARSUNO_WEB_URL` = production web base URL
  - `NAGARSUNO_API_URL` = production API base URL
  - `NAGARSUNO_PLAYWRIGHT_EXECUTABLE` = installed Chrome path (Windows)
- Run: `npm run test:e2e`

### Latest verified results

- **Production run (Chrome, Windows)** — `https://129.159.236.63.nip.io` (Mon Nov 30, 2026)
  - **Command**: `NAGARSUNO_WEB_URL=https://129.159.236.63.nip.io NAGARSUNO_API_URL=https://129.159.236.63.nip.io npm run test:e2e`
  - **Result**: **44 passed**, **3 skipped** (guarded Deepgram live mic tests), **0 failed**
  - **Visual coverage**: `visual-dependency-cards.spec.ts` (en/hi/kn × 360×844, 1024×768, 1440×900) — **pass**

