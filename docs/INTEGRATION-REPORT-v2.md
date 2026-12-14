# Integration report v2: security fixes applied in the isolated lab

m3u-editor v0.14.9 + m3u-proxy v0.5.3, patched, with the synthetic Xtream provider.

- **Date:** 2026-12-13
- **Scope:** lab only.
  - The original repositories were not modified (reference clones `editor` @ `fbcc1aec` and `src` @ `205c5de` still have clean status).
  - Nothing was pushed or deployed.
  - No real provider or credentials were used.
  - All ports are bound to 127.0.0.1.
- **Supersedes:** the "Proposed minimal fixes" section of `INTEGRATION-REPORT.md`. That report stays as the **baseline** (unpatched) evidence.

---

## 0. Bottom line

The two patch series were applied to separate work clones, built into lab images, and tested end to end. Every result below was measured on these final images:

| Image | ID | Built from |
|---|---|---|
| `m3u-poc/m3u-proxy:lab` | `sha256:898ed19c31b0…` | `sparkison/m3u-proxy:0.5.3` (pinned digest) + 4 proxy patches |
| `m3u-poc/m3u-editor:lab` | `sha256:6920d404b7f1…` | `sparkison/m3u-editor:0.14.9` (pinned digest) + 4 editor patches |

| Check | Result on the final build |
|---|---|
| Integration suite: 55 baseline tests + 20 new ones (75 results) | **75 PASS, 0 FAIL** |
| Admin password: fresh install, upgrade from the original image, forced change | **PASS** (3 scenarios, 9 checks) |
| m3u-proxy unit tests (upstream 816 + 27 new) | **843 passed**, 30 skipped, 0 failed |
| Log leak scan (provider credentials, host, viewer/admin passwords, API/DB/Redis secrets, session tokens) | **0 occurrences** in 14,825 log lines |
| Patches apply to clean clones | **Yes**: `git am` on fresh v0.14.9 / v0.5.3 clones gives byte-identical trees |

All 12 baseline bugs (INT-1 to INT-12) are fixed and pass their tests, with one exception. **INT-5 is only partly fixed**: provider credentials are still stored in plaintext inside the imported source URLs (13 of 13 in this lab). Unresolved and untested items are listed in §7. Nothing there is described as fixed.

**Licence:** both projects are CC BY-NC-SA 4.0. The patches do not change that. Commercial use still needs the authors' permission.

---

## 1. What was changed

### Priority 1: playback authorization and session ownership (m3u-proxy `playback_auth.py`, editor `PlaybackSessionService`)

- **Issuing sessions.** Every proxied play creates a session after the viewer authenticates in the editor (Xtream username and password).
  - The editor calls the proxy's management API `POST /playback/sessions` (`X-API-Token`).
  - The proxy returns a **256-bit random token** (`secrets.token_bytes(32)`).
  - The redirect URL carries only that token: `/m3u-proxy/stream/<id>?st=<token>`.
  - The proxy stores only `sha256(token)[:40]`, never the token itself.
- **Owner binding.** Each session belongs to its account (`auth:<playlist_auth_id>`) and is bound to one stream ID (set once, `HSETNX`).
  - It is also bound to a device fingerprint: HMAC of the client IP and User-Agent.
  - The client IP is taken from `X-Real-IP` only when the request comes from a configured trusted proxy. Otherwise it is the TCP peer.
- **What the proxy checks on every request.** `/stream`, `/hls` and `/dash` (GET and HEAD) must present a valid token. The proxy checks:
  - the token exists and is not revoked or expired;
  - the account has not expired;
  - the fingerprint matches;
  - the stream matches.
  - The answers are: 401 with no token, 403 for a bad token, 503 when the account limit is reached.
- **Identity is never taken from the URL.** The proxy strips `username`, `user`, `u`, `client_id`, `api_token` and `st` from the query, and `X-Username` and `X-Forwarded-For` from the headers. It injects its own trusted `client_id` and `username`.
  - The editor no longer merges `username` or `playlist_auth_id` into request input. It keeps them as server-side request attributes.
  - The Dispatcharr-compatible stream endpoint no longer falls back to anonymous access.
- **Revocation and expiry.** Sessions end on:
  - stop;
  - replacement;
  - a password change;
  - the account being disabled or deleted;
  - expiry.
  - Running connections are cut within the 2-second heartbeat, and revoked tokens are refused for good.
- **No upstream URLs in HLS playlists.** Rewritten HLS playlists carry no provider URL. Each link is an encrypt-then-MAC sealed reference (`ue=`) that only opens for its own stream ID. Plain `url=` links are refused.
- **Session tokens never logged.** Tokens are always redacted from the proxy logs, even with `LOG_ANONYMIZE=false`.

### Priority 2: connection accounting (Redis, atomic)

- **One atomic admission step.** A single Lua script does all of this per account:
  - prunes expired holds;
  - renews the session's own slot;
  - admits the session if `count < max_connections`;
  - otherwise lets the same device take over (the oldest same-device session is revoked), or refuses with 503.
  - Because one script does all of this, concurrent requests cannot both be admitted.
- **Joining a shared upstream.** It still creates the viewer's own session and slot. Upstream sharing is unchanged.
- **Holds:**
  - a live connection refreshes its slot every 2 s, with a 15 s hold;
  - a disconnected session is released after a 5 s grace;
  - an HLS request holds the slot for 30 s;
  - a fresh token holds its slot for 30 s before the player connects.
- **Movies and episodes stay charged while playing.** The session is held until `start + duration × (bytes sent ÷ total)`, using the title's duration. A viewer whose player has already downloaded the file is therefore still charged.
- **Xtream `active_cons`** now shows only the viewer's own sessions.

### Priority 3: security

- **Admin password.**
  - New installs get a random admin password (or `ADMIN_INITIAL_PASSWORD`), written to the config volume with mode 0600.
  - Upgrades rotate any account whose password is still `admin`.
  - `must_change_password` is now **enforced server-side** by the `EnsurePasswordChanged` middleware: every admin page redirects to the profile page and JSON requests get 403 until the password is changed.
- **Viewer passwords** are stored as bcrypt hashes.
  - Lookups go through one function, `PlaylistAuth::idsForCredentials`, used by all 11 call sites.
  - A successful check is cached briefly under an HMAC key, so the cache holds no password.
  - Failed logins are limited to 20 per minute per client address. Over the limit, requests are refused without any bcrypt work.
  - Unknown usernames take the same time as wrong passwords.
- **Provider credentials** in `xtream_config` (playlists and aliases) are encrypted with the app key (`EncryptedXtreamConfig` cast).
- **Posters and logos.** With the stream proxy on, they go through the logo proxy with **opaque sealed tokens**: AES-256-CBC + HMAC, no base64 of the URL. Legacy base64 logo URLs are refused by default.

### Priority 4: playback reliability

- **Pause and resume.** Paused clients (open connection, not reading) are kept for `PAUSED_CLIENT_TIMEOUT` = 1800 s instead of 10 s. The editor nginx `send_timeout` is now 1800 s and `proxy_read_timeout` 3600 s, up from the 60 s default.
- **HLS movies** now go through the playlist rewriter (`/hls/`) instead of the raw byte proxy.
- **HLS live upstream sharing:**
  - the media playlist is fetched once per second for all viewers;
  - a segment is downloaded once and streamed to every concurrent viewer as the bytes arrive, kept for 12 s for late joiners;
  - a viewer leaving does not cancel the download for the others;
  - failed downloads are never reused;
  - links stay the same across playlist refreshes.
- **Buffered data after revocation.** Per-container TCP buffer limits (sysctls) limit how much already-sent media can sit in socket buffers after a revocation. Without them, 14.7 MB was still received 60 s after the cutoff.

---

## 2. How it was tested

- **Lab setup.** Compose project `m3u-poc`: editor, proxy, Redis, and the synthetic Xtream origin. The test client container runs the same harness as the baseline (`lab/itest.py`), extended.
  - The harness cannot reach Docker. A host-side controller (`lab/ctl.sh`) carries out whitelisted actions: expire account E, change A's password, disable C, re-sync, and replay a URL from another container (other IP).
- **One build, one run.** The final suite ran **sequentially, in one run** (`lab/fullrun_final.sh`, 19:42–20:40 UTC) on the final images. The supplementary checks (4.11, 4.12, logo tokens, catalogue, admin scenarios) followed on the same images.
- **Earlier runs** that led to fixes are kept under `evidence-lab/prelim/` and are not counted.
- **Admin scenarios.** These ran in a separate throwaway compose project (`admintest/`, localhost port 36410), driven by Playwright through the real login form:
  - a fresh install of the patched image;
  - an upgrade from the **original** 0.14.9 image to the patched one on the same data;
  - the forced password change.
- **Unit tests.** m3u-proxy tests ran in a throwaway container from the lab image, with dev dependencies installed from PyPI.
  - The 816 upstream tests were run twice: on the original v0.5.3 (816 passed) and on the patched code.
  - **Mutation checks** confirm the new tests are not vacuous:
    - with IP/UA binding disabled, the 4 copied-URL tests fail;
    - with sharing disabled, 2 of the 6 sharing tests fail.
- **Not run: the m3u-editor test suite** (670 files). The published image has no dev dependencies or composer. Installing them needs GitHub downloads that this session's GitHub access refuses (HTTP 403). All 29 changed PHP files pass `php -l`. See §7.

---

## 3. Results for the requested tests (Priority 5)

| Requirement | Test | Result | Measured |
|---|---|---|---|
| A max-1 account cannot play two streams at the same time | P5.1, 4.5b, 4.9a–g | **PASS** | 2nd device: live 503, movie 503. Count stays 1 |
| … including simultaneous requests from the same account | P5.2-A, P5.2-C | **PASS** | 10 parallel requests: max 1 → exactly 1×200 + 9×503 (peak count 1). Max 2 → exactly 2×200 (peak 2) |
| Two accounts can watch the same live channel | P5.3, 4.1 | **PASS** | One upstream connection for both |
| Both accounts are counted independently | P5.4, 4.1b, 4.12 | **PASS** | A=1, B=1. Joining a shared stream is charged. The first viewer leaving moves no charge |
| One account disconnecting does not affect the other | P5.5, P5.5b, 4.11a–c | **PASS** | B released in 5.3 s; A kept playing at 118 kB/s and stayed charged. Abrupt TCP reset: same |
| A copied playback URL fails on another account or an unauthenticated client | P5.6, P5.6b, 6.2, 6.2c | **PASS** | Other UA 403; other IP 403; other IP and UA 403; token removed 401; forged token 403; claimed as account B 403; token on another stream 403. Injected `username` / `client_id` ignored |
| Revoked sessions cannot be reused | P5.7, P5.7b, P5.7c, P5.7d, 6.2b | **PASS** | Revoke stopped the stream in 0.3 s, reuse 403. Replaced session URL 403. Password change stopped the stream in 0.9 s (old password 401). Disable stopped the movie in 1.2 s |
| Expired accounts cannot continue beyond the expiry policy | P5.8-live, P5.8-movie, 6.3 | **PASS** | Policy: the proxy stops sending within 5 s of `expires_at`. Measured 1.4 s (live), 0.6 s (movie), 0.6 s (6.3). New streams 403, login 401 |
| Re-syncing the catalogue does not interrupt active sessions | P5.9 | **PASS** | Sync during live + movie + episode playback: 0 stalls, IDs unchanged, counts unchanged |
| A viewer stays charged for the whole playback, even when the proxy has already sent all the bytes | P5.10 | **PASS** | 180 s episode downloaded in 8.3 s; B stayed counted and a 2nd stream got 503 at 30/90/150 s; released at 185.4 s |
| Long-running playback | P5.11 | **PASS** | 7 min live at 115–118 kB/s throughout, count 1 the whole time |
| Movie pause/resume beyond 60 s | 5.8-vod, 5.9 | **PASS** | 90 s pause: resumed on the same socket. 5 min pause: resumed on the same socket, and a same-device Range reconnect gave 206 with correct bytes |
| Live pause/resume | 5.8-live, 5.9-live | **PASS** | 90 s and 5 min pauses resumed. Reopening gave 720 kB in 5 s |
| HLS VOD playback | 5.6 | **PASS** | Rewritten playlist with sealed `ue=` segment links, decodes with ffprobe |
| HTTP Range and seeking | 5.7-50, 5.7-90, 5.7-416 | **PASS** | 206 with bytes matching the provider at 50 % and 90 %. 416 beyond the end |
| HLS live upstream sharing | 5.2 | **PASS** | 2 accounts, 34 segments played: **17** origin segment requests (baseline 34) and **30** playlist requests (baseline 62). A=1, C=1 |
| Password guessing (added) | P5.12 | **PASS** | Wrong password 0.25 s vs unknown user 0.26 s. After 20 failures even the right password is refused in 0.04 s; works again after 60 s |

## 4. Full PASS / FAIL table (baseline → patched)

The complete table with the observed values for each test is in **`evidence-lab/results-table-final.md`** (75 rows); the raw data is in `evidence-lab/results.json`. In summary:

| Group | Tests | Baseline | Patched |
|---|---|---|---|
| Login (2.x) | 8 | 8 PASS | 8 PASS |
| Simultaneous (3.1) | 1 | PASS | PASS |
| Accounting (4.1–4.9, 4.11, 4.12) | 22 | 16 PASS / 6 FAIL | **22 PASS** |
| Formats (5.1, 5.3–5.9) | 13 | 10 PASS / 3 FAIL | **13 PASS** |
| HLS live (5.2) | 1 (+5.2b) | PASS; sharing FAIL | **PASS, shared** |
| Security (6.1–6.5) | 8 | 3 PASS / 5 FAIL | **8 PASS** |
| New Priority 5 tests (P5.1–P5.12) | 20 | n/a | **20 PASS** |
| Load (7.20, 7.50) | 2 | PASS | PASS (20 and 50 viewers on one account, 6 titles) |

The baseline rows below were produced by separate probes or manual checks, so they are not in `results.json`. Their patched status:

| Baseline row | Baseline | Patched | Evidence |
|---|---|---|---|
| 1.1–1.6 import, metadata, re-sync without duplicates | PASS | **PASS** | `evidence-lab/catalogue_after_resyncs.json`: after 12 sync runs (6 on the patched build), 3 live / 4 movies / 2 series / 6 episodes, 0 duplicate source IDs, channel IDs 1–7 unchanged. P5.9 |
| 4.10 VOD counted until played | FAIL | **PASS** | P5.10 |
| 5.10 channel switching | PASS | **PASS** | 4.5, 4.9a, P5.1b (same device: the old stream is cut in 0.2 s) |
| 5.2b HLS upstream sharing | FAIL | **PASS** | 5.2 (17 vs 34 segment requests) |
| 6.4c logo-proxy URLs reveal the provider host (base64) | PARTIAL | **PASS** | `evidence-lab/logo_token_check.json`: 6 provider images, all opaque tokens, 0 decodable; images served 200 |
| 6.6 default admin/admin | FAIL | **PASS** | `evidence-lab/admin_tests_final.txt` (§5.3) |
| 6.7a admin password hashed | PASS | **PASS** | `evidence-lab/security_db.txt` |
| 6.7b viewer passwords hashed | FAIL | **PASS** | All 6 are `$2y$12$` |
| 6.7c provider credentials at rest | FAIL | **PARTIAL** | `xtream_config` encrypted (`enc:`). **All 13 stored source URLs (3 live, 4 movies, 6 episodes) still contain the provider password** (§7) |
| 6.8 limits bypass through shared stream IDs | FAIL | **PASS** | 4.1b, 4.3, 4.9c/f/g, 4.12, P5.2–P5.4 |
| 6.9 logo-proxy SSRF | NOT TESTED | **NOT TESTED** | An active probe was blocked by this session's safety policy; static review only (§7) |
| 5.8-ct pause root-cause experiment | INFO | n/a | Replaced by 5.8 and 5.9 (PASS) |

---

## 5. Security evidence

### 5.1 Copied URL, ownership and revocation (P5.6 and P5.7, on the final build)

```
owner (A, own device)            200, still playing, count A=1
other UA, same IP                403 "playback session not valid for this client"
other IP, same UA                403   (replayed from the origin container, 172.19.0.4)
other IP, other UA               403
token removed                    401 "playback token required"
forged token                     403
token presented as account B     403
token on another stream ID       403
username=/client_id= injected    ignored (proxy logs the owner's label and its own client_id)
revoked → reuse                  403, stream stopped 0.3 s after revoke
password changed → reuse         403, stream stopped 0.9 s after the change, old password 401
account disabled → reuse         403, proxy stopped sending 1.2 s after disable
URL shape                        /m3u-proxy/stream/<stream_id>?st=<256-bit token>
```

### 5.2 Storage (`evidence-lab/security_db.txt`)

```
user admin                       bcrypt, must_change=false (lab admin was rotated in the baseline)
playlist_auths 1–6               hashed=yes, prefix $2y$12$
playlists.xtream_config          username=enc:…, password=enc:…; model decrypts correctly
source urls with provider pw    13 of 13 (3 live, 4 movie, 6 episode)   ← unresolved (§7)
redis db 6                       pb:s (sessions) / pb:a (active ZSET) / pb:as (per-owner sets)
session fields                   owner label fp max acct_exp created last_active revoked dur kind
                                 takeover stop_oldest stream_id   (no token, no password)
session key                      40-hex sha256 prefix of the token
```

### 5.3 Admin password (`evidence-lab/admin_tests_final.txt`; screenshots in `admintest/`)

| Scenario | admin/admin | Generated password | Pages before the change | JSON request | After the change |
|---|---|---|---|---|---|
| A. Fresh install (patched) | refused | works; file mode 0600 | `/`, `/playlist-auths`, `/users`, `/settings`, `/playlists` → **302 → /profile** | **403** | n/a |
| B. Original 0.14.9 (before upgrade) | **works**; all pages 200 | n/a | n/a | 200 | n/a |
| B. Same data after upgrade to patched | **refused** | works; `must_change=true` | all **302 → /profile** | **403** | n/a |
| C. Change via the forced-change dialog | n/a | stops working | n/a | n/a | `must_change=false`, new password works, all pages 200 |

### 5.4 Logs (`evidence-lab/logleak_final.txt`)

The scan covers proxy and editor container logs, Laravel and nginx log files, and proxy log files after the complete final run: 7,302 + 301 + 2,473 + 4,749 lines.

Zero occurrences of each of these:

- provider username, provider password, provider host;
- the 6 viewer passwords;
- the admin password;
- the proxy API token, the Postgres password, the Redis password;
- `st=` session tokens and `ue=` sealed URLs.

Before the logging fix, the proxy access log contained 99 tokens (found in this work and fixed by patch proxy-0003).

### 5.5 Viewer-facing responses (6.4, 6.4b, 6.4c)

- `get.php`, `xmltv.php`, `player_api.php` (streams, VOD info, series info) and the playback redirects contain no provider host or credentials. Posters and covers are served through opaque logo-proxy tokens.
- `active_cons` for idle viewer A was `0` while account L watched 2 streams. The baseline showed `2`.

---

## 6. Measured CPU and memory

The source is `docker stats` every ~6 s: `evidence-lab/stats_final_clean.csv`, summary in `evidence-lab/resources_final.txt`.

- CPU % is of one core.
- The editor container includes nginx, PHP-FPM, the embedded Postgres and the queue workers.
- Each window starts after the viewers connected.

| Window (final build) | Editor CPU avg / max | Editor RAM max | Proxy CPU avg / max | Proxy RAM max | Redis RAM |
|---|---|---|---|---|---|
| Idle after the run | 1.5 % / 28.8 % (scheduler tick) | 679 MiB | 0.9 % / 4.6 % | 118 MiB | 9 MiB |
| 1 live viewer, 7 min (P5.11) | 1.1 % / 21.1 % | 642 MiB | 0.5 % / 3.3 % | 104 MiB | 9 MiB |
| 20 viewers on one account (7.20) | 1.3 % / 2.5 % | 649 MiB | 2.0 % / 2.6 % | 115 MiB | 9 MiB |
| 50 viewers on one account (7.50) | 2.9 % / 4.4 % | 650 MiB | **6.3 % / 8.1 %** | 120 MiB | 9 MiB |

Compared with the baseline (`evidence/res_*.txt`):

- **Proxy CPU at 50 viewers rose from 2.3 % to 6.3 % average.** The cause is the per-connection send/receive wrapper and the 2 s heartbeat (one global watcher). The proxy also moved more data in the window (535 MB vs 322 MB sent). In absolute terms this is small.
- **Proxy memory is lower:** 120 vs 197 MiB.
- **Editor CPU is about the same** while streaming.
- **The editor memory figures are not comparable.** The baseline's 1.48 GiB was sampled in a different state, after the import and Horizon warm-up, so no saving is claimed.
- **Session issuance cost.** The first play by an account costs one bcrypt check of about 0.25 s; later plays use the 10-minute cache (about 0.06 s per request). A wrong password always costs about 0.25 s, which is why P5.12 limits failures.

---

## 7. Unresolved issues (not fixed, or not verified)

| # | Issue | Status / risk | Recommendation |
|---|---|---|---|
| U-1 | **Provider credentials in plaintext inside imported source URLs**: all 13 in this lab (`channels.url`: 3 live + 4 movies; `episodes.url`: 6) | **Not fixed** (INT-5 partial). Viewers never see them (6.4 PASS), but anyone with database access does | Store the URL template without credentials and add them from the encrypted `xtream_config` at play time. This touches the importer, so it was left out |
| U-2 | Playlist-alias and owner "custom passwords" (alternative Xtream logins) are still stored and compared in plaintext | Not fixed | Same hashing as `PlaylistAuth` |
| U-3 | TV device pairing (`DeviceAuthorizationController`) hands the stored viewer password to the device; that is now a bcrypt hash | **Static finding, not tested.** Pairing probably breaks | Issue a device-scoped token instead of the password |
| U-4 | Admin "share URL" screens show `YOUR_PASSWORD` instead of the viewer's password | By design: the password is no longer recoverable | Show it once at creation |
| U-5 | **DASH** playback under playback authorization: the token is not carried by DASH segment templates | **Not tested** (the synthetic provider has no DASH). DASH viewers would probably be refused (401). That is a functional break, not a hole | Put the token in the path, or set a cookie on the manifest response |
| U-6 | Broadcast / network endpoints (`/broadcast/<network>/…`) are not covered by playback authorization | Not changed | Add the same session check |
| U-7 | `XTREAM_ONLY_ENABLED` nginx mode does not pass the real client IP to the proxy, so sessions bind to the User-Agent only | Static finding, not tested | Add `X-Real-IP` to that template too |
| U-8 | **Data already sent at revocation.** It cannot be recalled. With the TCP buffer limits, at most **1.8 MB** (movie) and 0.13 MB (live) arrived after the proxy stopped sending, about 13 s of this 1.1 Mbps media | Mitigated, measured, inherent | Keep the sysctls. Lower `tcp_wmem` reduces it further |
| U-9 | **Pauses that the proxy cannot see.** A movie paused after the player has buffered everything is still released on the playback-time estimate. An **HLS** viewer who pauses (no requests) is released after 30 s and can resume within the token TTL if a slot is free | Accounting is approximate there | Player heartbeats would be needed. This is a protocol limit |
| U-10 | The connection registry (who to cut on revocation) is in memory: the proxy must run as **one process** | Admission and counts are atomic in Redis across processes. Cutting a running connection works only on the process that holds it | For multiple workers, broadcast revocations through Redis pub/sub |
| U-11 | **Fails closed.** Redis or the proxy's sessions API down → every play gets 503 | By design | Monitor Redis; run Redis with persistence |
| U-12 | `GET /playlist/{uuid}/sync` and `/epg/{uuid}/sync` are unauthenticated (UUID is the secret, throttled 5/min) | Pre-existing, unchanged. The playlist UUID is not exposed to viewers (verified) | Require the admin session or an API token |
| U-13 | Same household: a copied URL used on a second device with the **same public IP and the same player User-Agent** is treated as the same device. It shares the session: one slot, at most 2 connections | By design, limited by `PLAYBACK_MAX_CONNS_PER_SESSION` | Accept, or set `PLAYBACK_MAX_CONNS_PER_SESSION=1` and break players that probe MP4 with 2 connections |
| U-14 | Login limiting is per client address only. Viewers behind one NAT share the budget, and guessing from many addresses is not limited per account | Partly mitigated | Add a per-account limit with lockout protection, or CAPTCHA on the web portal |
| U-15 | The initial-admin-password file stays on disk after the password is changed. Its content no longer works (verified) | Low | Delete it automatically after the first change |
| U-16 | Logo-proxy SSRF (6.9) | **Not tested.** An active probe was blocked by this session's safety policy. Static review: `PrivateNetworkGuard` blocks private addresses by default | Test it in your own environment |
| U-17 | **m3u-editor's own test suite was not run** (dependencies unavailable here, §2) | Unknown. Tests that look up `PlaylistAuth` by plaintext password will need updating | Run `php artisan test` before deploying |
| U-18 | The admin UI loads assets from public CDNs (`ui-avatars.com`, refused in this lab) | Pre-existing privacy note | Self-host the assets |
| U-19 | Proxy CPU per viewer about 2.7× higher under load (§6) | Measured, small in absolute terms | Profile it if you plan for hundreds of viewers per proxy |

---

## 8. Problems found and fixed while implementing (for transparency)

These were found by the rebuilt-image tests, fixed, and retested in the final run:

1. **TCP autotuning kept about 20 MB of a movie playable after revocation.** Fixed with the buffer sysctls (P5.7d, P5.8-movie).
2. **Rewritten HLS segment links changed on every playlist refresh** (random nonce). This broke URL-based segment tracking. Fixed with a synthetic IV (5.2: 17 segments per player instead of 174 re-downloads).
3. **The proxy access log recorded session tokens** (99 lines). Fixed (proxy-0003; leak scan 0).
4. **The image runs migrations a second time against the `jobs` database.** That run overwrote the generated admin password file with a password that only matched the unused database, so the real admin could not log in. Fixed (editor-0003); verified by the admin scenarios.
5. **The first HLS sharing version buffered whole segments.** The upstream unit tests caught that this changed behaviour: a partial segment was retried, with a longer wait before the first byte. It was replaced by a streaming tee with the original semantics.
6. **Test-harness errors** (not product bugs), corrected:
   - the 5.9 reconnects used a different User-Agent from the paused player;
   - a misplaced comment disabled a 5-second play window;
   - the HLS test lacked its baseline precondition (provider output set to m3u8).

---

## 9. Files

| Path (under `run/`) | Content |
|---|---|
| `patches/m3u-editor/0001…0004.patch`, `patches/m3u-proxy/0001…0004.patch`, `patches/SHA256SUMS` | **Deliverable 1:** separate patch series |
| `patches/APPLY-PATCHES.md` | **Deliverable 7:** how to apply them to clean clones, configuration, migration and rollout |
| `INTEGRATION-REPORT-v2.md` | This report (deliverables 2, 4, 5, 6) |
| `evidence-lab/results-table-final.md`, `results.json`, `run_*.log`, `phases.log`, `fullrun.log` | **Deliverable 3:** full PASS/FAIL with observed values |
| `evidence-lab/security_db.txt`, `logleak_final.txt`, `logo_token_check.json`, `admin_tests_final.txt`, `catalogue_after_resyncs.json`, `admintest/*.png` | Security evidence |
| `evidence-lab/unittests/` | Unit test outputs: original vs patched, and the mutation checks |
| `evidence-lab/stats_final_clean.csv`, `resources_final.txt` | CPU and memory |
| `evidence-lab/prelim/` | Earlier runs on intermediate builds (not counted) |
| `INTEGRATION-REPORT.md`, `evidence/` | Baseline (unpatched) report and evidence |
| `images/`, `docker-compose.override.yml`, `lab/` | Lab image builds, compose override, harness and helpers |
