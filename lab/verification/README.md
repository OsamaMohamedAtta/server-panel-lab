# Verification re-run from this repository (2026-12-14)

Before the first commit, every available test was run again **from this repository's own files**, not from the original lab directory.

- The run used a clean copy of the working tree.
- Generated build output was deleted first, so everything was regenerated from `upstream/` and `patches/`.
- Fresh random secrets came from `lab/gen-env.sh`, and the stack and database were fresh.
- The only "provider" was the synthetic `test-origin`. No real provider was contacted and nothing was deployed.

## Steps and results

| # | Step | Command | Result | File |
|---|---|---|---|---|
| 1 | Patch checksums | `scripts/apply-patches.sh` | OK | — |
| 2 | Patched trees identical to the tested trees | `scripts/apply-patches.sh` | editor tree `5ffa9897…` and proxy tree `fac98241…`: **identical** | — |
| 3 | Image build contexts identical to the tested ones | `scripts/prepare-lab-images.sh`, `diff -r` against the original lab | **identical** (proxy 21 files, editor overlay 29 files + 2 nginx templates) | — |
| 4 | Rebuilt image contents identical to the tested images (`sha256:898ed19c31b0…`, `sha256:6920d404b7f1…`) | sha256 of every app file in both images | proxy `17a01d97…` = `17a01d97…`; editor `7f9de7b9…` = `7f9de7b9…`: **identical** (image IDs differ only by build timestamps) | — |
| 5 | m3u-proxy unit tests | `scripts/run-unit-tests.sh` | **843 passed, 30 skipped** (same as recorded) | `unit-tests.txt` |
| 6 | Mutation: device binding off | same | **4 failed / 17 passed**, as required (same as recorded) | `unit-tests.txt` |
| 7 | Mutation: segment sharing off | same | **2 failed / 4 passed**, as required (same as recorded) | `unit-tests.txt` |
| 8 | `php -l` on changed editor files | same | **29 files, 0 errors** | `unit-tests.txt` |
| 9 | Fresh stack bootstrap | `scripts/lab-bootstrap.sh` | healthy, catalogue 3 live / 4 movies / 2 series / 6 episodes, viewers A–L = IDs 1–6 | `bootstrap.log` |
| 10 | Integration suite (71 tests, 15 groups) | `lab/lab/fullrun_final.sh` | **71/71 PASS** (08:26–09:19 UTC) | `results.json`, `run_*.log`, `fullrun.log` |
| 11 | Collateral / misattribution (4.11a–c, 4.12) | `collateral.py`, `misattr.py` via poc-client | **4/4 PASS** → total **75/75 PASS** | `run_collateral.log`, `run_misattr.log` |
| 12 | Log scan for secrets and tokens (15 patterns, 13,686 lines) | `lab/lab/logleak.sh` | **0 occurrences** | `logleak_final.txt` |
| 13 | Storage check | `sec_db.php`, `urlcreds.php` | viewer passwords bcrypt; provider config encrypted; 13 source URLs still contain the synthetic provider password (known issue U-1) | `security_db.txt` |
| 14 | Logo URLs carry no provider host | `logotoken.py` | same result as recorded (0 decodable to host) | `logo_token_check.json` |
| 15 | Admin-password scenarios A/B/C | `lab/admintest/run.sh` | **PASS**; output identical to the recorded run | `admin_tests_verify.txt`, `admintest-screenshots/` |

`security_db.txt` shows `must_change=true` for the admin. That is expected: this fresh install's generated admin password was never changed. The recorded run had changed it.

**Not run:** m3u-editor's own PHPUnit suite. Its Composer dependencies could not be installed in this environment (U-17).

## Differences from the original lab (tooling only, no product code)

The patches and every file that ends up in the images are byte-identical to what was tested. These lab-tooling changes were made while moving the lab into this repository:

- **`lab/gen-env.sh`** now also generates viewer **E**. In the original lab, E was appended to `.env` by hand.
- **New scripts** in `scripts/`: `apply-patches.sh`, `prepare-lab-images.sh`, `build-lab-images.sh`, `run-unit-tests.sh` and `lab-bootstrap.sh`. They automate steps that were done by hand in the original lab.
  - `run-unit-tests.sh` uses the same pytest and mutation commands as the recorded run, but runs them on the pinned upstream proxy image with the patched tree mounted. The original run used the lab image.
- **Compose project name.** The verification run set `COMPOSE_PROJECT_NAME=m3u-verify` so it would not reuse the original lab's database volume. The compose files themselves are unchanged.
