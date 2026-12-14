#!/usr/bin/env bash
# Brings the isolated lab up from nothing and prepares the state the integration suite
# expects. Local machine only: the only published port is 127.0.0.1:36400, the backend
# network has no internet egress, and the only "provider" is the synthetic test-origin.
#
#   cd lab && ./gen-env.sh        # once: random secrets into lab/.env (git-ignored)
#   scripts/lab-bootstrap.sh       # build images, start stack, import, create viewers
#   lab/lab/fullrun_final.sh       # full integration suite (~60 min)
#
# Steps:
#   1. build the patched lab images (scripts/build-lab-images.sh)
#   2. docker compose up (lab/docker-compose.yml + override)
#   3. create the Xtream playlist that points at the synthetic origin, wait for the import
#   4. enable the playlist logo proxy (tests 4.11*), create viewer accounts A,B,C,D,E,L
#      (IDs 1-6 on a fresh database, as AUTH_IDS in lab/lab/run*.sh expects)
#   5. start the host-side controller lab/lab/ctl.sh (needed by expiry/revocation tests)
#
# The editor database lives in the named volume <project>_pgdata. Re-running on an
# existing database is safe for the playlist (skipped if present) but viewer IDs are only
# guaranteed to be 1-6 on a fresh one.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LAB="$ROOT/lab"
[ -f "$LAB/.env" ] || { echo "lab/.env missing: run lab/gen-env.sh first" >&2; exit 1; }

"$ROOT/scripts/build-lab-images.sh"

cd "$LAB"
docker compose build -q test-origin poc-client
docker compose up -d
echo "waiting for containers to become healthy..."
for i in $(seq 120); do
  s=$(docker inspect -f '{{.State.Health.Status}}' m3u-poc-editor m3u-poc-proxy m3u-poc-redis m3u-poc-origin 2>/dev/null | tr '\n' ' ')
  [ "$s" = "healthy healthy healthy healthy " ] && break; sleep 5
done
echo "health: $s"; [ "$s" = "healthy healthy healthy healthy " ] || exit 1

docker exec m3u-poc-editor mkdir -p /tmp/lab
for f in lab/*.php; do docker cp "$f" m3u-poc-editor:/tmp/lab/ >/dev/null; done

echo "== create playlist (synthetic origin only)"
docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/create_playlist.php
echo "waiting for the catalogue import (3 live, 4 movies, 2 series / 6 episodes)..."
for i in $(seq 120); do
  c=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/catcheck.php 2>/dev/null | tail -1)
  case "$c" in *'"live_channels":3,"vod_channels":4,"series":2,"episodes":6'*) break;; esac
  sleep 5
done
echo "catalogue: $c"
case "$c" in *'"live_channels":3,"vod_channels":4,"series":2,"episodes":6'*) ;; *) echo "import incomplete" >&2; exit 1;; esac

echo "== logo proxy + viewer accounts"
docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/logo_proxy.php
set -a; . ./.env; set +a
env_args=()
for k in A B C D E L; do u="VIEWER_${k}_USER"; p="VIEWER_${k}_PASS"; env_args+=(-e "$u=${!u}" -e "$p=${!p}"); done
docker exec "${env_args[@]}" m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/create_auths.php

echo "== host-side controller"
mkdir -p evidence-lab
nohup lab/ctl.sh "$LAB/evidence-lab" >/dev/null 2>&1 &
echo "lab/lab/ctl.sh running as pid $! (stop it with: kill $!)"
echo "ready. Editor UI: http://127.0.0.1:36400 (admin password: lab/data/initial-admin-password)"
