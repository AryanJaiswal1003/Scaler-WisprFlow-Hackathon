#!/usr/bin/env bash
# Start the development API with secrets from the SOPS-encrypted file.
# The secrets are decrypted into this process's environment only; nothing
# is written to disk. Needs sops, and the age key in ~/.config/sops/age/keys.txt.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
secrets="${NAGARSUNO_SECRETS_FILE:-$root/config/secrets.dev.sops.env}"
cd "$root/backend"
export APP_ENV="${APP_ENV:-development}"
export NAGARSUNO_INLINE_OUTBOX="${NAGARSUNO_INLINE_OUTBOX:-1}"
export JWT_SECRET="${JWT_SECRET:-local-dev-secret-0123456789abcdef}"
export DATABASE_URL="${DATABASE_URL:-sqlite:///./nagarsuno.db}"
export CHECKPOINT_SQLITE_PATH="${CHECKPOINT_SQLITE_PATH:-./langgraph-checkpoints.db}"
exec sops exec-env "$secrets" ".venv/bin/python -m uvicorn app.main:app --port ${PORT:-8000} --host 127.0.0.1"
