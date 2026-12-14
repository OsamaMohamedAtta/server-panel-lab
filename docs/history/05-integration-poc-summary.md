# Phase 5: integration-poc-summary

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

We now understand that the correct architecture is one Xtream API source, not a regular M3U import.
Before making any production changes, I want a complete integration proof of concept using ONLY the synthetic provider.
Do not access my real IPTV provider, do not use any real credentials, and do not deploy anything.
1. Full integration test
Run the actual m3u-editor and m3u-proxy applications together with the synthetic Xtream provider.
Do not rely only on mocked API responses or isolated scripts.
Verify that the editor can:

* Connect using one Xtream API source.
* Import Live categories and channels.
* Import VOD categories and movies.
* Import Series categories, series, seasons, and episodes.
* Import EPG.
* Refresh the catalogue without creating duplicates.

2. Create independent viewer accounts
Create at least four synthetic viewer accounts:

* Viewer A: max_connections = 1
* Viewer B: max_connections = 1
* Viewer C: max_connections = 2
* Viewer D: expired account

Test login, expiry enforcement, and account isolation.
3. Simultaneous playback test
Run these sessions simultaneously:

* A watches a Live channel.
* B watches a movie.
* C watches a series episode.
* Another valid test account watches a different movie.

Verify actual playback data, not just successful HTTP responses.
4. Connection accounting
Test:

* Two viewers watching the same Live channel.
* Two viewers watching different Live channels.
* Two viewers watching the same movie.
* Two viewers watching different movies.
* A viewer switching channels.
* A viewer stopping playback.
* A viewer disconnecting unexpectedly.
* An expired account attempting playback.
* A viewer exceeding max_connections.

For every test, report:

* Number of upstream provider connections.
* Number of viewer sessions.
* Account-level active connection count.
* Whether the limit was correctly enforced.
* Whether another viewer was disconnected unexpectedly.

5. Playback tests
Test:

* MPEG-TS Live.
* HLS Live.
* MP4 VOD.
* MKV VOD.
* MPEG-TS VOD.
* HLS VOD.
* Seeking and HTTP Range.
* Pause and resume.
* Long idle periods.
* Channel switching.

Use synthetic media only.
6. Security tests
Verify that:

* Playback URLs require valid viewer authorization.
* One viewer cannot use another viewer's session.
* Expired accounts cannot start new streams.
* Source credentials never appear in viewer-facing URLs or API responses.
* Default admin credentials are disabled.
* Passwords are securely hashed.
* Users cannot bypass connection limits by reusing shared stream IDs.

7. Final deliverables
Create:

* INTEGRATION-REPORT.md
* A test results table with PASS / FAIL / NOT TESTED.
* A list of confirmed bugs.
* A proposed minimal fix for each confirmed bug.
* Measured resource usage during simultaneous playback.
* A clear distinction between verified results and assumptions.

Do not silently modify the original projects.
If a bug requires a code change, create a separate patch or branch and explain the change before applying it.
The goal is to determine whether these two projects can realistically become the foundation of a reliable, multi-customer IPTV management platform.

## Answer

I ran the real m3u-editor 0.14.9 and m3u-proxy 0.5.3 together against the synthetic Xtream provider in a local Docker lab, using only lab credentials. The two projects can serve as a base for the catalogue and streaming, but not as a multi-customer platform as shipped: the account limits and playback links are not secure enough to sell subscriptions on.

The run produced 72 results: 49 PASS, 20 FAIL, 1 PARTIAL, 1 INFO and 1 NOT TESTED. Each result comes from the provider's own connection counters, the proxy's session list, and the exact count the editor uses to enforce limits. For movies and episodes, the received bytes were compared with the provider's files; every stream was decoded with ffmpeg; and ffmpeg itself played the viewer links as a real player.

**What works:**
- **Import:** one Xtream source brought in 3 live channels, 4 movies, 2 series (3 seasons, 6 episodes) and the EPG. It used only `player_api.php` and never called `get.php`.
- **Refresh:** five refreshes (one during playback, two after changing the stream format) left every ID unchanged, with no duplicates.
- **Logins:** A, B, C and E log in. Expired D is refused (401 at login, 403 for live, movies and episodes), and no connection to the provider is opened.
- **Simultaneous playback:** A on live, B on a movie, C on an episode and E on another movie all played at the same time. The movie and episode bytes were identical to the provider's files.
- **Formats:** MPEG-TS live, MP4, MKV and MPEG-TS movies, episodes, seeking (exact bytes at the new position) and the 416 response all pass. Channel switching took 0.4 s.
- **Disconnects:** stopping, or dropping the connection abruptly, freed the slot in about 1 s. No other viewer was ever disconnected.
- **Load:** 50 simultaneous viewers used 15 provider connections (3 shared live channels plus 12 individual movies). The proxy used about 3% of one core and under 200 MiB RAM. The editor uses about 1.45 GiB even when idle.

**Confirmed bugs, most serious first:**
1. **Account limits can be bypassed.** A viewer who joins a stream someone else opened is never charged, so a max-1 account played 3 streams at once. Watching the same title twice is also allowed. The account that opened a shared stream stays charged after leaving, so it can be wrongly refused while it has nothing playing.
2. **Copied playback links work for anyone.** The proxy link a viewer receives plays for anyone with no credentials, even after the owner stops, and the intruder is not charged.
3. **The default admin/admin login gives full access.** The "change your password" prompt only exists in the browser; the server serves every admin page.
4. **Credentials are stored in plaintext.** Viewer passwords and the provider's credentials are unencrypted in the database.
5. **Pausing for more than about 60 s ends playback.** Two default timeouts cause this, one in the editor's web server and one in the proxy.
6. **Viewers stop being counted before a movie or episode ends.** The proxy releases the session once it has sent the last byte, so for the final stretch the account is free and could open a second stream.
7. **HLS movies don't play at all.** HLS live plays but isn't shared: every viewer costs its own traffic to the provider. MPEG-TS live is shared and works.
8. **Smaller leaks.**
   - Every viewer sees the whole service's connection count instead of their own.
   - Poster images expose the provider's address; the editor's logo-proxy option hides it only behind easily decoded base64.
   - A stream already playing keeps going after the account expires; new streams are refused correctly.

**Not verified:**
- Real provider behaviour and real player apps (TiviMate, VLC and similar).
- The provider-wide connection limit.
- Whether the logo proxy can be abused to reach internal services: that test was blocked in this session, so I only read the code.

**Fixes, not applied.** I wrote patches for bugs 1, 2, 3, 5 (pause) and the connection-count leak, on separate local branches; the original projects are untouched. They are only syntax-checked, not run. Fixing bug 1 depends on fixing bug 2, because the per-account count trusts the username in the playback link. Bugs 4, 6, 7, 8 and expiry during playback have proposed fixes in the report but no patch yet.

The licence (CC BY-NC-SA 4.0) still rules out commercial use without the authors' permission, even with the fixes.

Should I apply the patches to rebuilt lab images and re-run the full suite to confirm they work?

Everything is in `/tmp/claude-0/s/141939399410/scratchpad/run/`, which is temporary storage, so download anything you want to keep:
- INTEGRATION-REPORT.md
- evidence/results.json
- patches/m3u-editor-v0.14.9-poc-fixes.diff
- patches/m3u-proxy-v0.5.3-poc-fixes.diff
