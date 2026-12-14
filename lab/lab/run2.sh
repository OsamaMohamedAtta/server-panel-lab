#!/bin/sh
# Same as run.sh but writes to evidence-lab/ (patched build) and requires explicit test names.
cd "$(dirname "$0")/.."
[ $# -gt 0 ] || { echo "usage: run2.sh <test>..."; exit 2; }
docker compose run --rm -T -e AUTH_IDS='{"A":1,"B":2,"C":3,"D":4,"E":5,"L":6}' \
  -v "$PWD/lab:/lab:ro" -v "$PWD/evidence-lab:/out" --entrypoint python3 poc-client -u /lab/itest.py "$@"
