#!/usr/bin/env bash
# Generates .env with strong random secrets and the lab viewer accounts (A-E, L).
# Refuses to overwrite an existing .env.
set -euo pipefail
cd "$(dirname "$0")"

if [ -e .env ]; then
  echo ".env already exists — not overwriting. Delete it first if you really want new secrets." >&2
  exit 1
fi

rand_hex() { openssl rand -hex "$1"; }

umask 077
cat > .env <<EOF
# Generated $(date -u +%Y-%m-%dT%H:%M:%SZ) — keep private, never commit.
TZ=Etc/UTC
PG_PASSWORD=$(rand_hex 24)
REDIS_PASSWORD=$(rand_hex 24)
M3U_PROXY_TOKEN=$(rand_hex 32)

# Viewer accounts to create in the editor UI (TEST-PLAN §5). Hex-only passwords are URL-path safe.
VIEWER_A_USER=poc_viewer_a
VIEWER_A_PASS=$(rand_hex 12)
VIEWER_B_USER=poc_viewer_b
VIEWER_B_PASS=$(rand_hex 12)
VIEWER_C_USER=poc_viewer_c
VIEWER_C_PASS=$(rand_hex 12)
VIEWER_D_USER=poc_viewer_d
VIEWER_D_PASS=$(rand_hex 12)
# Account E is expired/unexpired by the controller during the expiry tests
VIEWER_E_USER=poc_viewer_e
VIEWER_E_PASS=$(rand_hex 12)
# Load-test account (Max Connections 200), used only by "poc-client load"
VIEWER_L_USER=poc_viewer_load
VIEWER_L_PASS=$(rand_hex 12)

# New admin password to set on first login (replaces the default admin/admin).
ADMIN_NEW_PASSWORD=$(rand_hex 16)
EOF
chmod 600 .env
echo "Wrote .env (mode 600). Viewer and admin passwords are inside it."
