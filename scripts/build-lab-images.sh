#!/usr/bin/env bash
# Builds the two lab images (pinned upstream image digests + patched files).
# Tags match lab/docker-compose.override.yml. Nothing is pushed anywhere.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
"$ROOT/scripts/apply-patches.sh"
"$ROOT/scripts/prepare-lab-images.sh"
docker build -q -t m3u-poc/m3u-proxy:lab lab/images/proxy
docker build -q -t m3u-poc/m3u-editor:lab lab/images/editor
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E '^m3u-poc/m3u-(proxy|editor):lab '
