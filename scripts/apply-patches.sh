#!/usr/bin/env bash
# Builds patched source trees in build/ from the pinned upstream submodules + patches/.
# The submodules themselves are never modified.
#
#   scripts/apply-patches.sh            -> build/m3u-editor, build/m3u-proxy
#
# Verifies: submodule commits are the tested ones, patch checksums match SHA256SUMS,
# and the resulting git trees are byte-identical to the trees that were tested.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# name  upstream-commit  expected-tree-after-patches
PROJECTS=(
  "m3u-editor fbcc1aeca539a63c3fcbab29c5bbdfc497c3e543 5ffa9897306f757ac4394e1d37922cd70cd5c5df"
  "m3u-proxy  205c5de35aa232b00019a60bbb3292893e5af396 fac98241eea2e2fe3a8e28318f7368cdeb71c6ae"
)

git submodule update --init upstream/m3u-editor upstream/m3u-proxy >/dev/null

echo "== patch checksums"
(cd patches && sha256sum -c --quiet SHA256SUMS) && echo "ok"

mkdir -p build
for entry in "${PROJECTS[@]}"; do
  read -r name base tree <<<"$entry"
  have=$(git -C "upstream/$name" rev-parse HEAD)
  if [ "$have" != "$base" ]; then
    echo "upstream/$name is at $have, expected $base (run: git submodule update)" >&2; exit 1
  fi
  dst="build/$name"
  rm -rf -- "$dst"
  git clone -q --no-checkout "upstream/$name" "$dst"
  git -C "$dst" checkout -q -b lab/security-fixes "$base"
  git -C "$dst" -c user.name="PoC Lab" -c user.email="lab@localhost.invalid" \
      am -q --keep-cr "$ROOT/patches/$name"/*.patch
  got=$(git -C "$dst" rev-parse 'HEAD^{tree}')
  if [ "$got" != "$tree" ]; then
    echo "$name: patched tree $got != tested tree $tree" >&2; exit 1
  fi
  echo "== $name: $(ls "$ROOT/patches/$name"/*.patch | wc -l) patches applied, tree $got matches the tested tree"
done
