# Phase 3: live-vod-series-plan

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

One additional requirement is essential for my project.
I do not want a Live-TV-only system. I need a complete IPTV platform supporting:

1. Live TV channels.
2. Movies (VOD).
3. TV Series and episodes.

Different viewers must be able to watch completely different content simultaneously.
For example:

* Viewer A watches a live TV channel.
* Viewer B watches Movie A.
* Viewer C watches Episode 3 of Series B.
* Viewer D watches a different movie.

All four sessions must work simultaneously without interfering with each other.
Please extend the existing evaluation and test plan to verify:
A. Content support

* Can m3u-editor import and organize Live, Movies and Series?
* Does its Xtream Codes API expose the correct categories and content endpoints?
* Are movie and episode metadata, posters, categories and stream IDs handled correctly?
* Does it support common VOD formats and playback protocols?

B. Simultaneous playback
Test these scenarios using synthetic or legally authorized test media:

1. One Live channel + one Movie.
2. One Live channel + one Series episode.
3. Two different Movies simultaneously.
4. Two different Series episodes simultaneously.
5. Two viewers watching the same VOD title, including different seek positions.

C. Connection management

* Verify whether VOD creates an independent upstream connection per viewer.
* Verify whether seeking or pausing one viewer affects another.
* Verify how individual account connection limits work for VOD.
* Check whether Live sharing and VOD sessions are counted differently.
* Confirm that disconnecting one viewer does not interrupt another viewer's playback.

D. Capacity
Estimate bandwidth and server resources for:

* 10 simultaneous viewers.
* 50 simultaneous viewers.
* 100 simultaneous viewers.

Separate the estimates for shared Live channels and different VOD streams.
Important
Do not modify or deploy anything yet.
Do not use personal IPTV credentials.
Do not assume VOD and Series work correctly just because the API routes exist. Verify the actual source code and test the playback paths.
Update the test plan and show me the findings before proceeding.

## Answer

I've extended the plan and test kit to cover live TV, movies and series. The code supports all three, and your four-viewer mix should play simultaneously without interference. Per-account limits are less reliable for movies and episodes than for live TV.

Nothing has been deployed, no repository was changed, and no provider was contacted. Everything below comes from reading the code or from testing my own test tools in the sandbox. The editor and proxy themselves haven't run yet, so behaviour marked "predicted" still needs the real test run.

## A. Content support

- **Movies and series only import from an Xtream-type source** (or local media folders, WebDAV, Emby, Jellyfin or Plex). A plain M3U playlist turns every entry into a live channel, so it cannot give you a full platform.
- **The Xtream API looks complete in the code.** It has the movie and series category, list and detail actions, plus the `/movie/` and `/series/` playback addresses. Viewers see the editor's own IDs, never the provider's IDs or login.
- **Metadata carried through:** posters, plot, duration, categories, seasons, episode numbers and file type.
- **Formats:** MP4, MKV and MPEG-TS movies should play through the proxy unchanged, with seeking.
- **HLS movies (`.m3u8`) are probably broken.** The editor sends movies to the proxy's plain-file endpoint, but the proxy treats `.m3u8` as a live stream and passes the playlist through without fixing its segment links.

## B. Simultaneous playback

There are tests for all five scenarios you listed, plus your exact four-viewer example running together for 30 seconds. The code predicts every one passes:
- Live viewers of the same channel share one upstream connection.
- Every movie or episode viewer gets their own upstream connection, so seeking or pausing one viewer cannot affect another.

## C. Connection management (the weak spot)

- **Live and VOD count against the same limit.** One account with a limit of 1 cannot watch a channel and a movie at the same time, which is correct.
- **The live-TV bypass also applies to movies.** A second account that starts a movie someone else is already watching skips its own limit check.
- **Episodes share the miscount.** A second account on the same episode is checked, but the stream stays tagged to whoever started it, so the second account is never counted.
- **For VOD this costs real capacity.** Each uncounted viewer opens a real, separate connection to the provider. Live viewers of one channel cost one connection between them, but movie viewers cost one each.
- **The provider's connection limit is also bypassed for movies.** The editor assumes a second viewer of the same movie costs nothing extra, but each one opens its own provider connection. This can push you over the number of connections your provider allows.
- **Long pauses (predicted):** the proxy drops a paused viewer after about 10 seconds. Players that reconnect through the original movie address resume fine; players that reuse the proxy's address get an error after about 25 seconds idle.

## D. Capacity estimates

These assume HD at 5 Mbps, no transcoding, and 30% headroom. The CPU figures are estimates for the load test to confirm.

| Viewers | Live: upload / download | VOD: upload / download | Server |
|---|---|---|---|
| 10 | 50 / 25 Mbps | 50 / 50 Mbps | 2 vCPU, 4 GB |
| 50 | 250 / 100 Mbps | 250 / 250 Mbps | 4 vCPU, 8 GB |
| 100 | 500 / 175 Mbps | 500 / 500 Mbps | 6–8 vCPU, 8–16 GB, 1 Gbps symmetric |

- **VOD needs twice the network of live**, because nothing is shared: each viewer is downloaded from the provider and uploaded to the player separately.
- **Monthly traffic will likely cost more than the server.** At 3 hours a day, 100 viewers send about 20 TB a month, and VOD downloads add about the same again.
- **The proxy runs as one process.** Beyond about 100 viewers you'd need several proxies with sticky routing.

## Test kit changes

- **Test provider:** it now acts as a fake Xtream provider, with 3 live channels, 4 movies (MP4, MKV, TS, HLS) and 2 series with 6 episodes. Everything is generated from test patterns with a timecode on screen, so there is no third-party footage. It supports seeking and counts provider connections per title.
- **Validated in the sandbox:**
  - All files encode at about 1.1 Mbps.
  - Every Xtream action the editor's importer uses returns correct data.
  - Seeks return the exact bytes from the file, out-of-range requests and wrong passwords are rejected, and connections are counted per title.
  - The simulated player's throttling, seek, pause and resume work.
- **New test commands:** content checks, VOD playback, VOD limits and a load test. Run `load` while watching `docker stats` to replace the CPU estimate with a measurement.
- **Setup changes:** the playlist is now added as an Xtream source, and there are two new accounts: D, and L for load testing.

Files are in `/tmp/claude-0/s/141939399410/scratchpad/poc/`:
- TEST-PLAN.md
- docker-compose.yml
- gen-env.sh
- test-origin/
- poc-client/

Do you approve this plan for a first run on your machine, or do you want changes first?
