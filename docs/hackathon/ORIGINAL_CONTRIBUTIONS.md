# Original hackathon contributions (measured)

This report is based on **git history** in this repository: line deltas from the initial commit `ea7a14ab` to the current HEAD.

## Methodology

- Command: `git diff --numstat ea7a14ab..HEAD`
- Included as “code”: `.py`, `.ts`, `.tsx`, `.js`, `.jsx`, `.sh`, `.yml`, `.yaml`, `.sql`
- Excluded:
  - Lockfiles (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`)
  - `node_modules/`
  - `docs/` (documentation is valuable but not counted as “code” here)
  - `artifacts/` (generated outputs)
  - `contracts/` (generated contracts)

## Results (code only)

- **Total code added**: 28,533 lines
- **Total code removed**: 0 lines
- **Files changed (code-only filter)**: 239

### Breakdown by top-level area

- **backend/**: 14,411 added
- **apps/web/**: 13,659 added
- **deploy/**: 197 added
- **scripts/**: 14 added

## Notes / limitations

- This is a **delta** measurement. It does not attempt to distinguish “starter template” code from hackathon-written code if the starter template was not present in the initial commit.
- Generated/minified build output is excluded via file-type and path filters above.
- Docs contributions are excluded from the numeric total here, but are still part of the hackathon deliverable.

