## Frontend UI audit (NagarSuno)

### Route inventory (from `apps/web/src/app/router.tsx`)

- **Public**
  - **`/`**: Landing (demo entry, report composer)
  - **`/login`**, **`/register`**: Redirect to `/`
  - **`*`**: Missing/404
- **Citizen shell** (requires role `citizen` or `officer`)
  - **`/app`**: Citizen Home
  - **`/app/report`**: Start report conversation
  - **`/app/report/:conversationId`**: Report conversation
  - **`/app/complaints/:caseId`**: Complaint detail
  - **`/app/map`**: Map
  - **`/app/notifications`**: Updates
  - **`/app/privacy`**, **`/app/data`**, **`/app/memory`**: Privacy + data pages
- **Officer shell** (requires role `officer` or `admin`)
  - **`/officer`**: Officer desk
  - **`/officer/notifications`**: Officer updates
  - **`/officer/cases/:caseId`**: Officer complaint detail

### P0 / P1 defects found and fixed

- **P0 — Complaint dependencies unreadable (compressed text + badge squeeze)**  
  - **route**: ` /app/complaints/:caseId` → **“Who may need to act — What has to happen first”** (dependency cards)  
  - **root cause**: flex layout let the status badge shrink the title column; long status labels + missing `min-width: 0` forced character-level wrapping  
  - **fix**: `apps/web/src/features/graph/DependencyView.tsx` redesign to responsive CSS grid with `minmax(0, 1fr)` plus safer wrapping; `StatusLine` adjusted to wrap normally
  - **verification**: Playwright visual regression snapshots (EN/HI/KN × 360×844, 1024×768, 1440×900)

- **P1 — Sticky header obscured anchors / headings**
  - **root cause**: fixed/sticky header height not reflected in scroll padding
  - **fix**: header height tracked and applied to `scroll-padding-top` (dynamic CSS var)

- **P1 — Draft “More options” coordinate edits could desync from what gets sent**
  - **route**: `/app/report/:conversationId` → **Check your report** → **More options**
  - **root cause**: coordinate inputs are locally controlled; a fast “Save changes” click could read a stale draft snapshot, and the typed coordinate fields could mask the server copy after version bumps (e.g. evidence upload)
  - **fix**: `apps/web/src/features/report/ReportPage.tsx`
    - keep a `formRef` for the latest draft snapshot used by `save()`
    - `save()` compares against the server copy by value (not pointer-equality) before deciding to PATCH
    - typed coordinate fields clear themselves once the server draft matches, so the UI can’t display coordinates that weren’t actually saved
  - **verification**: `apps/web/e2e/principal-journey.spec.ts` passes reliably in production after redeploy

- **P1 — Demo officers could not act on unassigned demo-group tasks inside case view**
  - **root cause**: Officer task-action panel filtered strictly by `task.assigned_to === principal.id`; demo “claim on act” tasks start unassigned
  - **fix**:
    - **backend**: `/api/v1/users/me` now returns `is_demo` + `demo_group_id` (`backend/app/main.py`)
    - **frontend**: officer “Record what was done” panel shows unassigned tasks **only** when `principal.is_demo` (`apps/web/src/features/complaints/CasePage.tsx`)
  - **verification**: `apps/web/e2e/officer-responsibility.spec.ts` passes against production after deployment

### Responsive + multilingual verification evidence

- **Responsive overflow checks**: `apps/web/e2e/responsive-routes.spec.ts`
- **Dependency cards (multilingual visual)**: `apps/web/e2e/visual-dependency-cards.spec.ts`  
  Copied references: `docs/assets/screenshots/complaints/dependencies/`

