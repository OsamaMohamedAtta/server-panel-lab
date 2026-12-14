# Phase 1: evaluation

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

I want to evaluate the existing open-source M3U Proxy project before deploying it.
GitHub repository:
https://github.com/m3ue/m3u-proxy
Documentation:
https://m3ue.sparkison.dev/docs/proxy/overview/
My goal is to build a legitimate IPTV distribution system using an M3U source that is authorized for redistribution.
Please investigate the existing project and answer these questions:

1. Can it import an existing M3U playlist?
2. Does it support shared upstream connections for multiple viewers watching the same live channel?
3. Does it support HLS and MPEG-TS?
4. Does it provide individual authentication for viewers?
5. Can it limit concurrent viewers per account?
6. Does it provide Xtream Codes API compatibility?
7. Can it manage subscriptions, expiration dates and resellers, or would another panel be required?
8. What server specifications would be needed for a small test?

Important:

* Inspect the actual source code and documentation.
* Do not assume a feature exists without verifying it.
* Do not modify or deploy anything yet.
* Do not use any personal IPTV credentials.
* Give me a clear report and a recommended free testing setup.

## Answer

# Evaluation of m3u-proxy (and the m3u-editor app it depends on)

**Short answer:** m3u-proxy alone is a streaming engine with an admin API. It has no playlist import, no viewer logins and no Xtream API. Those features are in its companion app, **m3u-editor**, from the same authors. Together they cover questions 1–6. Neither has subscriptions, billing or resellers.

**Licence problem before anything else:** both repos are licensed **CC BY-NC-SA 4.0**, which forbids commercial use. If you plan to charge for this service, you can't legally use them without the authors' permission. Resolve that first.

**How I checked:** I read the source of both repos at their latest commits (proxy 25 Nov 2026, editor 1 Dec 2026) and the docs folders inside them. I couldn't read the docs site (m3ue.sparkison.dev) because this session's network doesn't allow that host. Nothing was modified, deployed or connected to any IPTV source.

| # | Question | m3u-proxy alone | With m3u-editor | Evidence |
|---|---|---|---|---|
| 1 | Import an M3U playlist | **No.** You register streams one URL at a time with `POST /streams`. | **Yes.** It imports M3U, Xtream, local files, Emby, Jellyfin, Plex. | `editor/app/Enums/PlaylistSourceType.php` |
| 2 | Shared upstream for viewers of the same channel | **Yes** | Yes | Stream ID is a hash of the upstream URL (`src/stream_manager.py` ~line 1028), so everyone on a channel joins one stream. Live TS: the first viewer reads from the provider and copies data to the others. If they leave, another viewer takes over the connection. HLS: shared. VOD: one connection per viewer, so seeking works. |
| 3 | HLS and MPEG-TS | **Yes, both.** Also DASH and optional FFmpeg transcoding. | Yes | Routes `/hls/{id}/playlist.m3u8`, `/stream/{id}`, `/dash/...` in `src/api.py` |
| 4 | Individual viewer authentication | **No.** One admin token (`API_TOKEN`) protects management only. The playback URLs have no login; anyone with the stream ID can play. The `username` it records is only a label for logs. | **Yes.** Per-viewer username/password ("Playlist Auth"), which can be enabled or disabled. | `editor/app/Models/PlaylistAuth.php`, `XtreamStreamController.php:91` |
| 5 | Concurrent-stream limit per account | **No per-account limit.** It only offers counting and "stop the oldest stream" by a metadata tag, for an external app to use. | **Yes.** Each viewer has a `max_connections` setting and can block new streams or stop the oldest. It only works when the playlist plays through the proxy. | `editor/app/Services/M3uProxyService.php:1039–1083` |
| 6 | Xtream Codes API | **No** (no matches anywhere in its code) | **Yes.** `/player_api.php`, `/get.php`, `/xmltv.php` and `/live/`, `/movie/`, `/series/{user}/{pass}/{id}`. | `editor/routes/web.php:161–165, 491–494` |
| 7 | Subscriptions, expiry dates, resellers | **No** | **Partly.** Each viewer has an expiry date (`expires_at`), and expired logins are refused. There are no plans, renewals, billing, credits or reseller accounts (no reseller or billing code found). | `PlaylistAuth::isExpired()`, `XtreamStreamController.php:96` |

**On question 7:** for paid plans, renewals or resellers you would need a separate panel, or your own small billing layer on top of m3u-editor. Its viewer accounts and expiry dates could be managed from that layer.

## Things to verify in testing

- **Limit with shared channels.** The editor counts a viewer's active streams by an account tag stored on each proxy stream. When two accounts watch the same channel, they share one proxy stream, which carries only one account tag. The second viewer may not count against their own limit. Test this before relying on limits.
- **Viewer passwords.** The editor checks them against the database in plain text (`where('password', $password)`), and Xtream URLs carry them in the path. Use a unique password per viewer and HTTPS in front.
- **Open playback URLs.** If you ever run the proxy without the editor, expose it only on an internal network. The editor's own compose file leaves the proxy port unpublished for this reason.

## Server specs for a small test

Neither repo states hardware requirements. These are my estimates:

- **Stack:** m3u-editor (includes PostgreSQL), m3u-proxy and Redis. The authors' `docker-compose.proxy.yml` runs all three, and images exist for both amd64 and arm64.
- **Small test (about 5–10 viewers, no transcoding):** 2 vCPU, 4 GB RAM, 20–40 GB SSD.
- **Bandwidth matters more than CPU:** the proxy only forwards data. Plan on about 3–8 Mbps per HD viewer outbound and about the same per *distinct* channel inbound, since shared channels are fetched once.
- **Transcoding:** a CPU encode takes roughly 1–2 cores per stream. Leave it off for the test.

## Recommended free test setup

1. **Host:** your own PC or laptop running Docker (zero cost, easiest). Alternatively, a free-tier cloud VM. Oracle's Always Free ARM VM is typically far above the specs above, but check its current terms and region availability.
2. **Deployment:** the editor's `docker-compose.proxy.yml`, with long random values for `M3U_PROXY_TOKEN`, `PG_PASSWORD` and `REDIS_PASSWORD`, and the proxy port left closed.
3. **Test source:** a public, freely licensed stream rather than any personal IPTV account. For example, make a two-line M3U pointing at the Big Buck Bunny HLS test streams, or use public broadcaster streams that permit embedding. Swap in your authorised source only later.
4. **Test plan:**
   - Create 2–3 viewer accounts with `max_connections=1` and an expiry date a few minutes away.
   - Connect two players to the same channel and confirm the proxy stats (`GET /stats`) show one upstream connection.
   - Test the account limit, including the shared-channel case above.
   - Confirm the expired account is refused.
   - Log in from an Xtream-compatible player app.

The two clones I inspected are in `/tmp/claude-0/s/141939399410/scratchpad/src` (proxy) and `/tmp/claude-0/s/141939399410/scratchpad/editor` (editor).

I can turn this into a shareable report page, or write out the exact test compose file and checklist, if that helps.
