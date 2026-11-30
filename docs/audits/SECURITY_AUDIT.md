# Production security audit (OCI)

Target: `https://129.159.236.63.nip.io`

This document records **observed runtime behavior** and the fixes applied during the post-deployment audit.

## Findings and fixes

### Demo account isolation (FIXED)

- **Issue**: demo login originally reused fixed demo identities (shared demo citizen/officer), which allows multiple evaluators to see each other’s test records.
- **Fix**: `/api/v1/auth/demo` now **mints a fresh isolated demo user** on each login (persona `citizen` or `officer`).
- Evidence: `scripts/prod_audit_security.py` on OCI shows two demo logins produce different user IDs and cross-user evidence reads return 404.

### Backend RBAC + object-level authorization (VERIFIED)

Evidence-backed checks executed against production:

- Unauthenticated calls to `/api/v1/users/me` and `/api/v1/cases` are blocked (401).
- Evidence objects are owner-isolated: a second demo user receives 404 for `/api/v1/evidence/{id}`.

Script: `scripts/prod_audit_security.py` (runs against `NAGARSUNO_PROD_BASE`, defaulting to the OCI URL).

### CORS (VERIFIED)

- For a random `Origin` header, `/api/v1/system/capabilities` does **not** respond with `Access-Control-Allow-Origin: *` (observed `None`).

### Exposed ports (VERIFIED)

On the VM, only these TCP listeners are present:

- 22 (SSH)
- 80/443 (Caddy → web/api)

### rpcbind on port 111 (FIXED)

- **Finding**: `rpcbind` was enabled and listening on port 111.
- **Evidence**: `rpcinfo -p` showed only `portmapper` on 111; no NFS services were running.
- **Fix**: `rpcbind.service` and `rpcbind.socket` were disabled and masked; port 111 is no longer listening.

### Host firewall (HARDENED)

- **Finding**: `ufw` was not installed; host relied on OCI network rules alone.
- **Fix**: installed `ufw`, set `default deny incoming`, allowed `OpenSSH`, 80 and 443.
- Verified: HTTPS remained reachable after enabling `ufw`.

## Open items / limitations

- Dependency CVE scanning is handled via CI (gitleaks + container/package scanning) and should be reviewed per release.
- Real microphone end-to-end testing requires a machine with a working mic and browser permission flow; automated verification is limited.

