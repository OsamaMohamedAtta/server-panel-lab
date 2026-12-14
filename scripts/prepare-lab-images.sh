#!/usr/bin/env bash
# Fills the Docker build contexts in lab/images/ from the patched trees in build/
# (run scripts/apply-patches.sh first). The generated files are git-ignored; only the
# Dockerfiles and register-classes.php are tracked.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
E=build/m3u-editor; P=build/m3u-proxy
[ -d "$E/.git" ] && [ -d "$P/.git" ] || { echo "run scripts/apply-patches.sh first" >&2; exit 1; }

# --- proxy: the image copies the whole patched src/ and main.py over /app
rm -rf lab/images/proxy/src lab/images/proxy/main.py
cp -r "$P/src" lab/images/proxy/src
cp "$P/main.py" lab/images/proxy/main.py
find lab/images/proxy/src -name __pycache__ -prune -exec rm -rf {} +

# --- editor: overlay = every file the patches add or change, except the two nginx
#     configs, which the upstream Dockerfile installs as /etc/nginx/conf.d/*.tmpl
rm -rf lab/images/editor/overlay lab/images/editor/laravel.tmpl lab/images/editor/xtream.tmpl
base=$(git -C "$E" merge-base HEAD fbcc1aeca539a63c3fcbab29c5bbdfc497c3e543)
git -C "$E" diff --name-only --diff-filter=AM "$base" HEAD | while read -r f; do
  case "$f" in
    docker/8.4/nginx/laravel.conf) cp "$E/$f" lab/images/editor/laravel.tmpl ;;
    docker/8.4/nginx/xtream.conf)  cp "$E/$f" lab/images/editor/xtream.tmpl ;;
    *) mkdir -p "lab/images/editor/overlay/$(dirname "$f")"; cp "$E/$f" "lab/images/editor/overlay/$f" ;;
  esac
done
if git -C "$E" diff --name-only --diff-filter=DR "$base" HEAD | grep -q .; then
  echo "patches delete or rename files; the overlay build cannot express that" >&2; exit 1
fi
echo "proxy context: $(find lab/images/proxy -type f | wc -l) files; editor overlay: $(find lab/images/editor/overlay -type f | wc -l) files"
