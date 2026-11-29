# NagarSuno backend working rules

- Read BACKEND_SPEC.md and PROGRESS.md before changing the architecture; consult the supplied detailed specification for complete requirements.
- Inspect the existing implementation and preserve unrelated work.
- Work on the backend and its integration contracts; do not build the React frontend during the backend phase.
- Keep authentication, object-level permissions, explicit citizen approval, keyless startup and honest simulation labels intact.
- Use migrations for schema changes. Do not expose secrets or real citizen data.
- Validate implemented behavior with relevant tests and record actual results and limitations in PROGRESS.md.
- Record significant architecture decisions, use regression tests for defects, and do not report unexecuted checks as passed.
