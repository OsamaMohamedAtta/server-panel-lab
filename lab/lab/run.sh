#!/bin/sh
cd "$(dirname "$0")/.."
docker compose run --rm -T -e AUTH_IDS='{"A":1,"B":2,"C":3,"D":4,"E":5,"L":6}' \
  -v "$PWD/lab:/lab:ro" -v "$PWD/evidence:/out" --entrypoint python3 poc-client -u /lab/itest.py "$@"
