# server-panel-lab

The source of truth for an **isolated, non-commercial test lab** built from **m3u-editor** and **m3u-proxy**, plus a set of security patches developed and verified in that lab.

> **Licence: CC BY-NC-SA 4.0, non-commercial only.** Both upstream projects and everything in this repository are under that licence.
> - **No commercial-use permission has been obtained or is claimed.** Do not run a paid service, subscriptions or a reseller panel on this code without written permission from the upstream authors.
> - See [`NOTICE.md`](NOTICE.md) for attribution and [`LICENSE`](LICENSE) for the full licence text.

> **Lab status, not production-ready.** The patches pass the lab suite but have known unresolved issues (see [below](#known-unresolved-issues)). Nothing here has been deployed. Do not connect a real IPTV provider to the lab: it is designed to run only against the synthetic origin in `lab/test-origin/`.

## What is pinned

| Component | Version | Where |
|---|---|---|
| m3u-editor | v0.14.9 `fbcc1aec` | `upstream/m3u-editor` (git submodule, unmodified, full history) |
| m3u-proxy | v0.5.3 `205c5de` | `upstream/m3u-proxy` (git submodule, unmodified, full history) |
| Editor base image | `sparkison/m3u-editor:0.14.9@sha256:4fb35fa6…6f9` | `lab/images/editor/Dockerfile` |
| Proxy base image | `sparkison/m3u-proxy:0.5.3@sha256:572b467c…226f88` | `lab/images/proxy/Dockerfile` |
| Redis | `redis:8.2.2-alpine3.22` | `lab/docker-compose.yml` |
| Security patches | 4 editor + 4 proxy | `patches/` (checksums in `patches/SHA256SUMS`) |

`scripts/apply-patches.sh` checks that the patched trees are **byte-identical** to the trees that were tested:
- editor tree `5ffa9897…`
- proxy tree `fac98241…`

## Layout

```
upstream/            pinned upstream submodules (never modified)
patches/             the patch series (git am format), SHA256SUMS, APPLY-PATCHES.md,
                     superseded-proposals/ (earlier unapplied drafts, history only)
scripts/
  apply-patches.sh       upstream + patches -> build/<project>, verifies trees
  prepare-lab-images.sh  build/ -> lab/images/* build contexts (generated, git-ignored)
  build-lab-images.sh    the two steps above + docker build of the lab images
  run-unit-tests.sh      proxy pytest + mutation checks + php -l (no stack needed)
  lab-bootstrap.sh       fresh stack: build, up, synthetic import, viewers, controller
lab/
  docker-compose.yml           hardened lab stack (loopback-only UI, internal backend network)
  docker-compose.override.yml  switches to the patched lab images
  gen-env.sh, .env.example     random local secrets -> lab/.env (git-ignored)
  images/                      Dockerfiles for the lab images
  test-origin/                 synthetic Xtream-style provider (ffmpeg test patterns)
  poc-client/                  test-harness container
  lab/                         integration harness (itest.py), controller, PHP helpers
  admintest/                   admin-password scenarios (throwaway stack + Playwright)
  tools/                       source inspection helper
  evidence/                    baseline (unpatched) results, logs, screenshots
  evidence-lab/                patched-build results, logs, screenshots, unit-test output
  verification/                re-run of every test from this repository (see below)
docs/
  TEST-PLAN.md                 the test plan
  INTEGRATION-REPORT.md        baseline report (original images)
  INTEGRATION-REPORT-v2.md     patched report: changes, results, unresolved issues
  history/                     earlier phases recovered from the working session
licenses/                      upstream licence files, verbatim
```

## Quick start (local lab only)

Requirements:
- Docker with Compose v2.
- Network access to Docker Hub and PyPI (for the unit tests).
- Node.js with Playwright, only for `lab/admintest`.

```bash
git clone --recurse-submodules https://github.com/OsamaMohamedAtta/server-panel-lab.git && cd server-panel-lab
```

```bash
scripts/apply-patches.sh
```

```bash
scripts/run-unit-tests.sh
```

```bash
(cd lab && ./gen-env.sh)
```

```bash
scripts/lab-bootstrap.sh
```

```bash
lab/lab/fullrun_final.sh
```

The full integration suite takes about 60 minutes.
- It writes `lab/evidence-lab/results.json` and the `run_*.log` files.
- It needs the controller that `lab-bootstrap.sh` starts.
- When it is done, stop the stack with `docker compose down -v` in `lab/`, and stop the controller with the pid that bootstrap printed.

`lab/admintest/run.sh` runs the admin-password scenarios on its own throwaway stack (port 127.0.0.1:36410).

Network exposure of the lab:
- The only published port is `127.0.0.1:36400`, the editor UI.
- The proxy, Redis and the synthetic origin sit on an internal Docker network with no internet egress.

## Test results

Recorded in the lab on 2026-12-13 (`docs/INTEGRATION-REPORT-v2.md`), then re-run from this repository's own files on 2026-12-14 before the first commit. Details: [`lab/verification/README.md`](lab/verification/README.md).

| Check | Recorded (2026-12-13) | Re-run from this repo |
|---|---|---|
| Patched trees identical to the tested trees | n/a | identical |
| Rebuilt image file contents identical to the tested images | n/a | identical |
| m3u-proxy unit tests | 843 passed, 30 skipped | 843 passed, 30 skipped |
| Mutation checks (tests fail when a protection is disabled) | 4 + 2 failures, as required | 4 + 2 failures, as required |
| `php -l` on changed editor files | 29 files, 0 errors | 29 files, 0 errors |
| Integration suite (synthetic provider) | 75/75 PASS | 75/75 PASS (fresh stack, fresh secrets) |
| Admin-password scenarios A/B/C | PASS | PASS (identical output) |
| Log scan for secrets and tokens | 0 occurrences | 0 occurrences |

**Not run:**
- m3u-editor's own PHPUnit suite. Its Composer dependencies could not be installed in the lab environment.
- See U-17 below.

## Known unresolved issues

Full table: `docs/INTEGRATION-REPORT-v2.md` §7. The most important ones:
- **U-1:** provider credentials remain in plaintext inside imported source URLs in the database.
- **U-2:** alias and owner custom passwords are not hashed.
- **U-3 / U-5:** TV device pairing and DASH playback are untested and probably broken under the new playback authorization.
- **U-10:** the revocation registry is in memory, so the proxy must run as a single process.
- **U-11:** playback fails closed when Redis is down.
- **U-16:** logo-proxy SSRF was not actively tested.
- **U-17:** the editor's PHPUnit suite was not run.

## Branches

- `main`: the stable, verified baseline.
- `develop`: integration and testing. Changes land here first and reach `main` only after the full test set above passes.

## Rules for this repository

- Never commit real provider URLs or credentials, customer data, production playlists, or anything from `lab/.env` or `lab/data/`. `.gitignore` covers the known paths; check `git status` before every commit.
- Changes to upstream code go **only** through new patch files in `patches/`, with the tree hashes in `scripts/apply-patches.sh` updated. The submodules stay at the pinned upstream commits.
- A patch counts as done only when the unit tests, the integration suite and the admin scenarios pass on images rebuilt from this repository.
