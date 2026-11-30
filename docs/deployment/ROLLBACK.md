# Rollback (OCI)

Rollback must preserve data. NagarSuno does **not** attempt destructive database schema downgrades in production.

## What “rollback” means here

- Redeploy a previously known-good **application commit/image**
- Keep Postgres volumes intact
- Accept that forward migrations may make older code incompatible (so rollback has to be validated per release)

## Implementation

Scripts:

- `deploy/oci/ops/deploy.sh`: records current commit, takes a pre-deploy backup, deploys a target ref, runs health checks, and rolls back to the previous commit on failure.

## Current limitation

The OCI directory used for deployment must be a **git checkout** to support commit-based deployment and rollback.

