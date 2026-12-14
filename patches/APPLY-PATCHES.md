# Applying the security patches to clean clones

These patches were developed and tested only in the isolated Docker lab. Nothing was
pushed or deployed, and the original repositories were not modified. Both projects are
licensed CC BY-NC-SA 4.0 (non-commercial), and that applies to the patched code too.

| Project | Base (tag / commit) | Patches | Size |
|---|---|---|---|
| m3u-editor | v0.14.9, `fbcc1aec` | `m3u-editor/0001…0004` | 31 files, +816 / −67 |
| m3u-proxy | v0.5.3, `205c5de` | `m3u-proxy/0001…0004` | 9 files, +1437 / −19 (of which ~560 are tests) |

`SHA256SUMS` lists the checksums. Verified: each series applies with `git am` to a
fresh clone of its base, and the result is byte-identical to the tested tree.

**The two series depend on each other. Deploy them together** (see step 5).

## 1. Apply

```bash
git clone https://github.com/m3ue/m3u-proxy.git && cd m3u-proxy
```

```bash
git checkout -b security-fixes 205c5de
```

```bash
git am /path/to/patches/m3u-proxy/*.patch
```

```bash
git clone https://github.com/m3ue/m3u-editor.git && cd m3u-editor
```

```bash
git checkout -b security-fixes fbcc1aec
```

```bash
git am /path/to/patches/m3u-editor/*.patch
```

If a later upstream version is the target, rebase the branch onto it (`git rebase <tag>`)
and expect conflicts in `M3uProxyService.php`, `XtreamStreamController.php` and
`stream_manager.py`, which change often upstream. Re-run every test below after a
rebase: do not assume a rebased patch keeps its security properties.

## 2. Build

- **m3u-proxy:** the repository Dockerfile needs no change. The new module
  `src/playback_auth.py` uses only the standard library.
- **m3u-editor:** three new classes are added
  (`App\Casts\EncryptedXtreamConfig`, `App\Http\Middleware\EnsurePasswordChanged`,
  `App\Services\PlaybackSessionService`). Building from the repository runs
  `composer install`, which regenerates the autoloader, so nothing extra is needed.
  - If you instead overlay the patched files on the published image (as the lab did),
    the image's authoritative classmap must be updated. See
    `images/editor/register-classes.php` and `images/editor/Dockerfile` in the lab.
    Otherwise the app fails with "Class … not found".
- The nginx changes (`send_timeout 1800s`, `proxy_read_timeout 3600s` on the
  `/m3u-proxy` locations) are in `docker/8.4/nginx/*.conf` and are part of the patch.

## 3. Configuration

### m3u-proxy

| Variable | Default | Set it to |
|---|---|---|
| `PLAYBACK_AUTH_REQUIRED` | `true` | Keep `true`. `false` restores the old open URLs. Use it only during the rollout step below. |
| `PLAYBACK_TRUSTED_PROXIES` | `127.0.0.1/32,::1/128` | **Required:** the address or hostname of whatever forwards viewers to the proxy. With the editor's built-in `/m3u-proxy` route that is the editor container, e.g. `127.0.0.1/32,m3u-editor`. Only these peers may supply `X-Real-IP` / `X-Forwarded-For`. If it is wrong, every session is bound to the editor's address and IP binding is weakened. |
| `PLAYBACK_BIND_IP`, `PLAYBACK_BIND_UA` | `true` | Keep both. Disable `PLAYBACK_BIND_IP` only for viewers whose address changes mid-session (mobile) and accept that a copied URL then works from any address with the same User-Agent. |
| `PLAYBACK_TOKEN_IDLE_TTL` / `PLAYBACK_TOKEN_MAX_TTL` | 4 h / 24 h | Token lifetime. |
| `PLAYBACK_HOLD_TTL`, `PLAYBACK_RELEASE_GRACE`, `PLAYBACK_PENDING_TTL`, `PLAYBACK_HLS_IDLE`, `PLAYBACK_HEARTBEAT_INTERVAL` | 15, 5, 30, 30, 2 s | Accounting windows, as tested. |
| `PLAYBACK_MAX_CONNS_PER_SESSION` | `2` | Players probe MP4 with 2 connections. |
| `PLAYBACK_ENCRYPT_UPSTREAM_URLS` | `true` | Keep. Playlists then carry no provider URLs. |
| `PAUSED_CLIENT_TIMEOUT` | `1800` | How long a paused (open, not reading) client is kept. |
| `HLS_PLAYLIST_SHARE_SECONDS`, `HLS_SEGMENT_SHARE_SECONDS`, `HLS_SEGMENT_SHARE_MAX_BYTES` | 1, 12, 16 MiB | HLS upstream sharing. `0` disables it. |
| `LOG_ANONYMIZE` | `true` | Playback tokens are redacted from logs even when this is `false`. |
| Redis | required | Sessions and counts live in Redis (`REDIS_ENABLED=true`). If Redis is unavailable, playback fails closed (HTTP 503). |

### m3u-editor

| Variable | Default | Meaning |
|---|---|---|
| `PLAYBACK_SESSIONS_ENABLED` | `true` | The editor issues a per-viewer session for every proxied play. It must match the proxy's `PLAYBACK_AUTH_REQUIRED`. |
| `ADMIN_INITIAL_PASSWORD` | unset | Optional initial admin password (≥ 12 characters). If unset, a random one is written to `ADMIN_INITIAL_PASSWORD_FILE`. |
| `ADMIN_INITIAL_PASSWORD_FILE` | `/var/www/config/initial-admin-password` (mode 0600) | Where the generated password is written. It must be changed at first login (enforced server-side). Delete the file afterwards: the password in it stops working once changed. |
| `VIEWER_LOGIN_MAX_FAILURES` | `20` | Failed viewer logins allowed per client address per minute. |
| `STREAM_PROXY_HIDES_ARTWORK` | `true` | Serve posters through the logo proxy when the stream proxy is on, so provider hosts are not exposed. |
| `LOGO_PROXY_ALLOW_LEGACY_URLS` | `false` | Accept old base64 logo-proxy URLs. Keep `false`. |
| `APP_KEY` | existing | **Back it up.** Provider credentials in `xtream_config` are now encrypted with it. Without it they cannot be recovered. |

### Host / container

The lab sets these on the proxy and editor containers:

```yaml
sysctls:
  net.ipv4.tcp_wmem: "4096 65536 524288"
  net.ipv4.tcp_rmem: "4096 131072 524288"
```

Without them, Linux TCP autotuning lets 20+ MB of a movie sit in socket buffers, and that
data stays playable for minutes after a session is revoked or the account expires
(measured in the lab: 14.7 MB received 60 s after the cutoff; with the limits, ≤ 1.8 MB).

## 4. Database migration (one-way)

`2026_12_13_100000_security_hardening` runs automatically on start. **Back up the
database first.** Its `down()` does nothing. It:

1. **Admin password:** rotates any account whose password is still `admin`, sets
   `must_change_password`, and writes the new password to the file above.
2. **Viewer passwords:** hashes all `playlist_auths` passwords (bcrypt). They can no
   longer be displayed, so share URLs show `YOUR_PASSWORD`. Viewers keep their
   passwords.
3. **Provider credentials:** encrypts the username and password in
   `playlists.xtream_config` and `playlist_aliases.xtream_config`.

The image also replays migrations against the `jobs` database. The admin and hardening
migrations skip that connection (patch 0003).

## 5. Rollout order

The patched editor calls the proxy's new `/playback/sessions` API, and a patched proxy
with `PLAYBACK_AUTH_REQUIRED=true` refuses the old editor's URLs. Either:

- **Simplest:** stop both, deploy both, start both. Viewers reconnect once.
- **Without a gap:**
  1. Deploy the proxy with `PLAYBACK_AUTH_REQUIRED=false`.
  2. Deploy the editor.
  3. Set `PLAYBACK_AUTH_REQUIRED=true` and restart the proxy.

  Until step 3, copied URLs still work.

Old playlists and links keep working for viewers: Xtream URLs contain the viewer's
username and password, and the editor issues a fresh session for each play. Only the
proxy's own `/m3u-proxy/stream/<id>?username=…` links stop working, and those are the
vulnerability.

## 6. Verify after applying

- **m3u-proxy unit tests:**

  ```bash
  pip install -r requirements-dev.txt
  ```

  ```bash
  python -m pytest --ignore=tests/integration tests
  ```

  Expected: 843 passed, 30 skipped. That is the 816 upstream tests (run in
  compatibility mode by `tests/conftest.py`) plus 27 new ones in
  `test_playback_auth.py` and `test_hls_sharing.py`, which run with enforcement on.
- **m3u-editor tests:** not run in the lab, because the published image has no
  dev dependencies. Run `php artisan test` in a development checkout before
  deploying. Tests that create `PlaylistAuth` rows and look them up by plaintext
  password may need updating, because passwords are now hashed.
- **Integration:** rerun the lab suite (`lab/fullrun_final.sh`) against the new
  images. The report lists the expected PASS results.
