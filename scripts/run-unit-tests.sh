#!/usr/bin/env bash
# Checks that need no running stack (same commands as the recorded run in
# lab/evidence-lab/unittests/final.txt):
#   1. m3u-proxy pytest suite on the patched tree (tests/integration excluded: needs live services)
#   2. mutation checks: the new playback-auth / HLS-sharing tests must FAIL when the
#      protection they cover is switched off
#   3. php -l on every PHP file the editor patches add or change
#
# Needs build/ from scripts/apply-patches.sh. PyPI must be reachable for the pytest deps.
# Behind a TLS-intercepting proxy, set PIP_CA_BUNDLE=/path/to/ca.pem.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROXY_IMAGE=sparkison/m3u-proxy:0.5.3@sha256:572b467cdb8c79fe909311f38ac3e52a49e7c46d7cb48bc12084140744226f88
EDITOR_IMAGE=sparkison/m3u-editor:0.14.9@sha256:4fb35fa6cd2f4d5c76370c455980ecc0a1c187238676fc0ec036e146312716f9
[ -d build/m3u-proxy/.git ] && [ -d build/m3u-editor/.git ] || { echo "run scripts/apply-patches.sh first" >&2; exit 1; }

ca_args=()
if [ -n "${PIP_CA_BUNDLE:-}" ]; then ca_args=(-v "$PIP_CA_BUNDLE:/ca.crt:ro" -e PIP_CERT=/ca.crt); fi

echo "== m3u-proxy unit tests (patched tree, pinned upstream image)"
docker run --rm -v "$ROOT/build/m3u-proxy:/srcro:ro" "${ca_args[@]}" --entrypoint sh "$PROXY_IMAGE" -c '
  cp -r /srcro /tmp/w && cd /tmp/w
  python -m ensurepip --default-pip >/dev/null 2>&1
  python -m pip install -q -r requirements-dev.txt >/dev/null 2>&1 || { echo "pip install failed"; exit 2; }
  echo "-- full suite"
  python -m pytest -q -p no:cacheprovider --ignore=tests/integration tests -rf 2>&1 | grep -E "^FAILED|passed|failed"
  echo "-- mutation: device binding off (copied-URL tests must FAIL)"
  PLAYBACK_BIND_IP=false PLAYBACK_BIND_UA=false python -m pytest -q -p no:cacheprovider tests/test_playback_auth.py 2>&1 | grep -E "^FAILED|passed|failed" | cut -c1-150
  echo "-- mutation: segment sharing disabled (sharing tests must FAIL)"
  sed -i "s/if tee is None or tee.error is not None:/if True:/" src/stream_manager.py
  python -m pytest -q -p no:cacheprovider tests/test_hls_sharing.py 2>&1 | grep -E "^FAILED|passed|failed" | cut -c1-150
'

echo "== php -l on PHP files the editor patches add or change (pinned upstream editor image)"
base=fbcc1aeca539a63c3fcbab29c5bbdfc497c3e543
files=$(git -C build/m3u-editor diff --name-only --diff-filter=AM "$base" HEAD | grep '\.php$' | tr '\n' ' ')
docker run --rm -v "$ROOT/build/m3u-editor:/src:ro" --entrypoint sh "$EDITOR_IMAGE" -c '
  n=0; bad=0
  for f in "$@"; do n=$((n+1)); php -l "/src/$f" >/dev/null 2>&1 || { echo "SYNTAX ERROR: $f"; bad=$((bad+1)); }; done
  echo "php -l: $n files, $bad syntax errors"; [ $bad -eq 0 ]' sh $files
