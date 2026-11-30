# Backup and restore (OCI)

NagarSuno runs on a single Always Free VM. Backups are therefore **best-effort** and primarily protect against operator mistakes, not VM loss.

## Database backups

Scripts (repo):

- `deploy/oci/ops/backup_db.sh`: creates a `pg_dump -Fc` backup and a `.sha256` file, with retention rotation.
- `deploy/oci/ops/restore_test_db.sh`: restores a dump into an isolated database (default `nagarsuno_restore_test`) and runs sanity counts.

Example OCI paths (from an executed run):

- Backup dir: `/opt/nagarsuno/backups/`
- Dump file: `/opt/nagarsuno/backups/<timestamp>-<commit>.dump`

## Restore safety

- Restores are performed into a **separate database name** so production records are not overwritten.
- This does not roll back migrations in production; it only validates that a backup is usable.

## Off-server backups (recommended, opt-in)

To protect against VM loss, copy the dump files to an external target (object storage / drive) on a schedule.
This requires explicit credentials/configuration and is intentionally not enabled by default.

