# NagarSuno AI Evaluation Report

Date: 2026-11-29

## Dataset

Created `datasets/evaluations/complaint_scenarios.json` with 30 synthetic civic complaint scenarios and 5 held-out IDs: `S026` through `S030`.

Coverage includes simple complaints, ambiguous reports, multiple civic issues, missing/incorrect locations, Hindi, Kannada, code-switching, conflicting evidence, repeated reports, citizen corrections, escalation requests, unsupported requests, bad files and provider-failure cases.

Structural validation run:

`backend\.venv\Scripts\python.exe -c "...json load/assert..."` -> `30 5`.

## What Was Actually Verified

- Deterministic dependency orchestration for the principal pothole-plus-water scenario was verified through backend lifecycle tests.
- Source-backed routing now orders prerequisite water review before dependent road restoration.
- Browser journeys verify citizen intake, evidence upload handoff, officer task handling, map persistence, analytics and escalation paths in the deterministic local environment.

## Not Yet Scored

No aggregate model-accuracy score is reported in this pass. The current backend does not provide a general live LLM intake adapter whose outputs can be scored across this dataset, and live provider credentials for Deepgram, Wispr Flow, Gemini and Azure were unavailable.

The dataset is ready for a future evaluator, but this report must not be read as evidence that live model inference, multilingual speech recognition or live photo classification passed these 30 scenarios.

## Current Verdict

AI intelligence readiness: `CONDITIONALLY READY`.

Reason: NagarSuno has traceable deterministic routing, workflow checks, consent gates, simulated/live-provider capability separation and tested department dependency behavior. It is not yet `READY` for production AI claims because the 30-scenario set has not been executed against live model inference and provider-backed evidence analysis.
