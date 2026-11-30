# Production readiness report (OCI)

## Verified deployed commit

- Previously verified deployed commit: `2fbabd99`
- Note: the OCI VM directory `/opt/nagarsuno` was deployed as a file copy (no `.git`), so commit recording/rollback-by-commit required additional work (see “Rollback mechanism”).

## Public HTTPS endpoint status

- App: `https://129.159.236.63.nip.io` (HTTP 200 observed)
- Capabilities: `https://129.159.236.63.nip.io/api/v1/system/capabilities` (HTTP 200 observed)
- OpenAPI: `https://129.159.236.63.nip.io/openapi.json` (HTTP 200 observed after Caddy routing fix)

## Security findings and fixes (runtime evidence)

### Demo login isolation (fixed)

- Demo login now creates a **fresh demo user per login** (no shared demo identity leak).
- Evidence: `scripts/prod_audit_security.py` against OCI:
  - unauthenticated `/api/v1/users/me` blocked (401)
  - unauthenticated `/api/v1/cases` blocked (401)
  - cross-user evidence read returns 404

### Host attack surface (hardened)

- **rpcbind (111/tcp+udp)**: disabled + masked; no port 111 listener remains.
- **Firewall**: `ufw` installed; default deny incoming; allows `OpenSSH`, 80, 443.
- **Externally listening ports** (server-side `ss`): 22, 80, 443 only.

Details: `docs/audits/SECURITY_AUDIT.md`

## Live AI provider integration status

Observed on OCI at `/api/v1/voice/capabilities`:

- No speech providers configured (Deepgram/Wispr/Sarvam all reported `configured=false`).
- This is intentional to avoid accidental paid usage without explicit credentials.

Configuration matrix: `docs/setup/PROVIDER_CONFIGURATION.md`

## Voice-first experience verification

- **Server live transcription**: not verified on OCI (no credentials configured).
- **Real microphone end-to-end**: blocked on providing at least one STT credential (Deepgram or Wispr Flow) and running a real browser + mic session.
- Automated tests for voice exist but do not substitute for real mic verification.

## End-to-end citizen/officer workflow

Verified via API-level evidence in production:

- Citizen demo login, consent grant, conversation creation, draft creation, evidence upload and access isolation.
- Full UI-only workflow audit (every page/button) remains pending; Playwright suite should be re-run after final repo push and production redeploy.

## Database and evidence storage audit

### Migrations

- `alembic_version`: `040` on OCI.

### Evidence storage mode

- OCI is configured for **database-backed evidence** (no MinIO; no public bucket).
- Evidence is stored in Postgres tables (`evidence_assets`); `stored_objects` remains unused in database mode.

### Backup and restore (executed)

- Backup script: `deploy/oci/ops/backup_db.sh`
  - Example run created: `/opt/nagarsuno/backups/20261130T122443Z-unknown.dump` + `.sha256`
- Restore test (isolated DB): `deploy/oci/ops/restore_test_db.sh`
  - Restored into: `nagarsuno_restore_test`
  - Sanity query after restore showed non-zero counts for `users`, `evidence_assets`, `citizen_cases`.

Limitations:

- Same-VM backups protect against operator mistakes, not VM loss.
- Off-server backups require configuring an external target (object storage / drive) and must be opted-in.

## Resource and performance baselines

### VM snapshot (captured)

- RAM: ~11 GiB total, ~1.0 GiB used
- Disk `/`: 96 GiB total, ~9.1 GiB used
- Containers running: caddy, web, api, worker, redis, database

### HTTP latency baselines (executed)

- Script: `scripts/prod_benchmark.py`
- Report: `docs/testing/PERFORMANCE_REPORT.md`

## Reliability and observability

- Automatic service recovery: systemd-managed Compose service in place; containers use `restart: unless-stopped`.
- Health endpoints exist: `/health/live`, `/health/ready`.
- Log rotation: pending explicit Docker logging limits on the OCI compose file.

## Genuine deployment and rollback mechanism

- Scripts added (repo): `deploy/oci/ops/deploy.sh`, `deploy/oci/ops/backup_db.sh`, `deploy/oci/ops/restore_test_db.sh`
- Blocker found: production directory `/opt/nagarsuno` is not a git checkout, so deploy-by-commit and rollback-by-commit were not yet executed end-to-end.

## Cost verification

- OCI: VM is ARM64 Always Free shape; public IP in use; disk utilization is low.
- External providers: not configured on OCI today → no paid usage triggered by default.

## Remaining blockers requiring owner involvement

- Provide at least one STT provider credential (Deepgram or Wispr Flow) if live microphone-to-transcript must be demonstrated.
- Docker is not available on this Windows agent machine → clean-room local Docker verification must be evidenced via CI and/or OCI VM.

