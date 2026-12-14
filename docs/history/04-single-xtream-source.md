# Phase 4: single-xtream-source

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

I have confirmed that my only upstream source is an Xtream-style M3U Plus URL using get.php, with type=m3u_plus and output=m3u8.
Do not use the actual URL or credentials I shared in ChatGPT.
Please investigate the following using a synthetic source with the same URL structure:

1. Can m3u-editor import this type of M3U Plus URL directly?
2. Does the returned M3U contain Live, Movies and Series entries, or does the editor need additional API endpoints?
3. Can the same source's player_api.php provide structured VOD and Series metadata?
4. Can the editor use that same upstream account as one source for the complete catalogue?
5. If the M3U response contains only Live channels, can the editor retrieve Movies and Series from the same provider account without adding a second provider?
6. What is the best architecture for importing and refreshing this single source?

Important:

* Do not assume m3u_plus automatically contains Movies and Series.
* Do not invent missing metadata.
* Do not use another upstream provider.
* Do not connect to my real provider.
* Do not implement or deploy anything yet.

Show me the exact technical requirements and limitations.

## Answer

Short answer: **use the same account, but don't import the `get.php` URL.** Add it to m3u-editor as an **"Xtream API" playlist** built from that URL's host, port, username and password. That one source can give Live + Movies + Series + EPG, provided your provider's `player_api.php` works. Only a check against your real source can tell; the script I wrote below does that check.

I ran nothing against a real provider and deployed nothing. Everything was tested against a fake provider that uses the same URL shape (`http://test-origin:8080/get.php?username=poc&password=synthetic-test-only&type=m3u_plus&output=m3u8`). Its `get.php` can return either live entries only or live + `/movie/` + `/series/` entries. Neither mode adds `tvg-type` or metadata the catalogue doesn't have.

## Answers

**1. Can m3u-editor import this `get.php` URL directly?** Yes, as an "m3u8 url" playlist, but it becomes **live channels only**.
- The editor downloads the URL once and makes every entry a channel: `is_vod => false` at `ProcessM3uImport.php:949`, groups set to `'live'` at `:2389/2399`.
- `tvg-type` is stored as text and never used to sort anything.
- Movies and episodes in the file would appear as flat "live channels": no seasons, no episode numbers, no VOD metadata.

**2. Does m3u_plus contain Movies and Series?** It depends on the panel and can't be assumed. My script reports counts by path type (`/live/`, `/movie/`, `/series/`). Even if they are there, the M3U path doesn't use them as Movies or Series, so the answer doesn't change the architecture.

**3. Can the same source's `player_api.php` give structured VOD/Series data?** Yes, if the provider supports it. The editor's Xtream type calls:
- `user_info`, then `get_live_categories` / `get_live_streams`;
- `get_vod_categories` / `get_vod_streams`, and `get_vod_info` for each **enabled** movie;
- `get_series_categories` / `get_series`, and `get_series_info` for each **enabled** series;
- `xmltv.php` for the EPG, when "Import EPG" is on.

It then builds `/live/`, `/movie/` and `/series/` URLs itself and never calls `get.php`.

**4. Can one account be the single source for the whole catalogue?** Yes: one playlist, one set of credentials. In the lab it gave 3 channels, 4 movies and 2 series (with seasons and episodes), and the EPG. That was the same whether the fake `get.php` returned only live entries or everything.

**5. If m3u_plus has only Live, can Movies and Series still come from the same account?** Yes, through `player_api.php` on the same host and port with the same login. No second provider is involved. If that API isn't available on your account, the answer is **no**: you're limited to live (plus flat "channels").

**6. Best architecture:**
- **One "Xtream API" playlist.** Don't also add the `get.php` URL as an M3U playlist: that duplicates every live channel and adds nothing.
- **Form values:**
  - URL = `scheme://host:port` only. If you paste the full `get.php` URL into that field it passes form validation but breaks every API call.
  - Username and password = the values from the URL's query string.
  - Input Stream Format `m3u8`, or `ts`, whichever your provider allows. `ts` uses the proxy's one-connection-per-channel sharing, which the earlier plan already tests.
  - Import Live + VOD + Series and turn on Import EPG.
- **Enable categories selectively.** Movie and series details are fetched one request per enabled item.
- **Refresh:** a daily automatic sync at an off-peak hour, resync on failure, and the provider request delay turned on (it's off by default; 500 ms).
- **Lock down:**
  - Set `ALLOWED_PLAYLIST_DOMAINS` to your provider's host so no other source can be added.
  - Keep the stream proxy on so viewers never see your provider credentials, which sit inside every stored stream URL.
  - Keep the default login off.

## Requirements to check on your real source

| Requirement | If it fails |
|---|---|
| `player_api.php` answers on the **same scheme, host and port** as `get.php` and accepts the same login (`auth=1`) | Live only; movies and episodes become flat channels |
| VOD categories and streams return items | No Movies from this account |
| Series categories, series and episode lists return items | No Series |
| `container_extension` is set on movies | The editor fills in `mkv` (movies) or `mp4` (episodes) itself (`XtreamApiController.php:986/1404`). That is a guess, not provider data, and playback may fail |
| Movie and series metadata fields are filled | They stay empty. The editor adds nothing unless you configure TMDB yourself |
| `xmltv.php` returns an EPG | You'd need another EPG source, or run without a guide |
| Your chosen format is in `allowed_output_formats` | Use the other format |
| The account's `max_connections` | This one number limits the whole service: one connection per live channel being watched, plus one per movie or episode viewer |

## Limitations

- **Everything depends on the provider's `player_api.php`.** Having a `get.php` link doesn't guarantee the API works: some panels serve playlists from a different host or CDN, disable the API for some accounts, or rate-limit it.
- **An M3U playlist can't be converted to Xtream later.** Switching re-imports the catalogue as new items.
- **The earlier bugs still apply.** In particular, HLS movies may not play, and movie and episode viewers can get around the per-account and provider connection limits.
- **The licence (CC BY-NC-SA 4.0) still limits both projects to non-commercial use.**

## What I added and verified

- **Fake provider:**
  - `get.php` with a live-only or full mode, chosen by the new `M3U_PLUS_MODE` setting in the compose file.
  - `xmltv.php`.
  - Live HLS for `.m3u8` channels.

  Tested locally:
  - **`get.php`:** both modes give the right counts and URL shapes, and wrong credentials get 401.
  - **Live HLS:** four requests were served by one shared encoder, and the segments are valid H.264/AAC.
  - **EPG:** `xmltv.php` returns 3 channels and 21 programmes.
  - **Compose file:** still validates.
- **Inspection script, `tools/inspect_source.py`:** read-only, for you to run yourself later on your own machine.
  - It reads the URL from an environment variable or a hidden prompt, makes about 12 requests at one per second, and opens no stream.
  - It prints only counts, field names and URL shapes. Against the fake provider, its output contained neither the host nor the credentials.
- **Test plan section 11:** a code-path comparison, tests S1–S6 with predicted results, the architecture, and the requirements and limitations above.

One fix along the way: my first live-HLS test froze on a locking bug (now fixed) and left four empty test files in `damascus-motors`. I deleted them, and that repo is clean again.

Files are in `/tmp/claude-0/s/141939399410/scratchpad/poc/`:
- `/tmp/claude-0/s/141939399410/scratchpad/poc/TEST-PLAN.md`
- `/tmp/claude-0/s/141939399410/scratchpad/poc/tools/inspect_source.py`
- `/tmp/claude-0/s/141939399410/scratchpad/poc/test-origin/origin.py`
- `/tmp/claude-0/s/141939399410/scratchpad/poc/docker-compose.yml`
