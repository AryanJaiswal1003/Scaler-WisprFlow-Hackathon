# NagarSuno backend specification index

The source specifications were provided as two attached documents: the NagarSuno final architecture and the backend continuation beginning at section 11.1. This file is a concise working index, not a replacement for the detailed source documents. The second document explicitly scopes this phase to the backend and its frontend handover, not building the React frontend.

## P0 requirements

- FastAPI application with PostgreSQL, migrations, keyless startup, health and capability reporting; all simulated integrations labelled.
- Authenticated and isolated citizen cases, distinct physical issues and department tasks, explicit version-bound approval, idempotent submission, dependency enforcement and auditable history.
- Persistent LangGraph workflows with durable PostgreSQL checkpoints, clarification and approval interruptions, replay-safe domain writes and bounded execution. Domain records remain authoritative.
- Text fallback and simulated voice, private evidence and truthful image assessments, provider abstraction, geospatial/jurisdiction and responsibility routing with provenance and uncertainty.
- Preserve official responses separately from versioned resolution assessments; check incomplete tasks, missing actions and evidence without claiming physical verification. Support disputes and grounded, approval-bound escalation export.
- Privacy and consent, object-level permissions, tests for replay, concurrency, recovery and failures; backend-to-frontend contracts, OpenAPI, build report and evidence.

The full requested specification also covers structured memory, optional live voice and model providers, PostGIS, Redis-backed jobs and an outbox, observability, demo scenarios, and production-structured deployment. Optional features may be deferred only with explicit reporting; do not present unverified integrations as working.
