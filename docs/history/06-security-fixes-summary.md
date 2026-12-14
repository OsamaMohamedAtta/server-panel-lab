# Phase 6: security-fixes-summary

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

Yes. Apply the proposed fixes, but ONLY in the isolated Docker lab.
Do not modify the original repositories, do not push commits, and do not deploy anything.
I want a security-first implementation, not just patches that make the existing tests pass.
Priority 1 — Playback authorization and session ownership
Fix the copied playback URL vulnerability first.
Requirements:

* Every playback request must be authenticated and authorized.
* A viewer must not be able to use another viewer's playback session.
* Do not trust a username or account ID supplied directly in a playback URL.
* Use securely generated session tokens.
* Bind each session to its actual owner.
* Stopping or expiring a session must revoke its playback authorization.
* Prevent unauthorized reuse of shared stream IDs.

Priority 2 — Correct connection accounting
After authorization is fixed:

* Count actual viewer sessions per account.
* Enforce max_connections atomically to prevent concurrent race-condition bypasses.
* Joining a shared upstream stream must still create an independently owned viewer session.
* Disconnecting one viewer must not disconnect other viewers.
* A viewer must not remain charged after disconnecting.
* A viewer must remain charged for the full lifetime of playback, including when the proxy has already downloaded the media bytes.
* Test simultaneous requests from the same account.

Priority 3 — Security
Fix:

* Default admin/admin credentials.
* Server-side enforcement of admin password changes.
* Secure password hashing for viewer accounts.
* Encryption or secure secret management for provider credentials.
* Prevent provider credentials and internal provider URLs from leaking through API responses, logs, posters, or playback links.
* Prevent unauthorized access to administrative endpoints.

Priority 4 — Playback reliability
Fix and retest:

* Movie pause/resume beyond 60 seconds.
* Live pause/resume.
* HLS VOD playback.
* HTTP Range and seeking.
* Long-running playback.
* Account expiry during active playback.
* HLS Live upstream sharing, if technically supported without breaking playback.

Priority 5 — Full regression tests
Rebuild the Docker images with the patches and rerun the complete integration suite.
Add tests specifically proving:

* A max-1 account cannot play two streams simultaneously.
* Two different accounts can watch the same shared Live channel.
* Both accounts are counted independently.
* One account disconnecting does not affect the other.
* Copying a playback URL to another account or an unauthenticated client fails.
* Revoked sessions cannot be reused.
* Expired accounts cannot continue playback beyond the defined expiry policy.
* Re-syncing the catalogue does not interrupt active sessions.

Deliverables

1. Separate patch files for m3u-editor and m3u-proxy.
2. Updated integration report.
3. Full PASS / FAIL results.
4. Security test evidence.
5. Measured CPU and memory usage.
6. A list of unresolved issues.
7. Clear instructions for applying the patches later to clean repository clones.

Do not claim a fix is complete unless the rebuilt applications pass the corresponding integration tests.
Keep the original repositories untouched.

## Answer

The fixes are applied and tested in the Docker lab only. The original repositories are unchanged, nothing was pushed or deployed, and no real provider was contacted. All final results come from one complete run on the final rebuilt images.

**Results**

| Check | Result |
|---|---|
| Integration suite (55 baseline tests + 20 new) | **75 of 75 PASS** (baseline had 14 FAIL) |
| Admin password: fresh install, upgrade from the original image, forced change | **PASS** |
| m3u-proxy unit tests (816 upstream + 27 new) | **843 passed, 0 failed** |
| Log scan for credentials, passwords, tokens, provider host | **0 found** in 14,825 lines |
| Patches on fresh v0.14.9 / v0.5.3 clones | Apply cleanly; result identical to the tested code |

All the Priority 5 tests you listed pass:

- **Max-1 accounts:** a second device is refused with HTTP 503. 10 simultaneous requests from one max-1 account let exactly one through.
- **Shared live channel:** two accounts watch it over one upstream connection and are counted 1 and 1. One leaving doesn't affect the other.
- **Copied URLs:** they fail for another device, IP, account, stream, or a client with no token.
- **Revocation:** a revoked session's stream stops within 1.2 s and its URL can't be reused.
- **Expiry:** an expired account's stream stops within 1.4 s of expiry.
- **Re-sync:** a re-sync during playback causes no interruption.

**Problems the rebuilt-image tests caught, all fixed and retested**

- About 20 MB of a movie stayed playable after revocation because of Linux TCP buffering. Capping the container TCP buffers reduced it to at most 1.8 MB.
- The proxy access log recorded viewers' session tokens.
- The image runs migrations a second time against its separate jobs database. That overwrote the generated admin password file, which would have locked the admin out.
- HLS segment links changed on every playlist refresh.
- The upstream unit tests showed my first HLS-sharing version changed how partial segments are handled; it was rewritten to keep upstream's behaviour.
- Viewer logins had no rate limiting, and response times revealed which usernames exist. Both are now fixed and tested (P5.12).

**Not fixed or not verified** (the report lists 19 items)

- **Provider credentials at rest:** they are encrypted in the playlist settings, but all 13 imported source URLs still hold the provider password in plaintext.
- **Alias and owner logins:** their custom passwords are still stored in plaintext.
- **Probably broken, untested:** TV device pairing, because it relies on readable passwords, and DASH playback, because the synthetic provider has no DASH.
- **Accounting limits:** a pause the proxy can't see (an HLS pause, or a movie fully downloaded) is only approximately accounted.
- **Single proxy process:** cutting off a revoked stream only works within one proxy process.
- **Fails closed:** if Redis is down, all playback returns 503.
- **Never run:** m3u-editor's own test suite, because its dependencies come from GitHub, which this session can't reach. All 29 changed PHP files pass a syntax check. A security probe of the logo proxy also wasn't run, because this session's safety policy blocked it.
- **CPU:** the proxy uses more under load (6.3% vs 2.3% of one core at 50 viewers), still small. Memory is in the report.

The applied database changes can't be undone: viewer passwords become hashes, and provider credentials are encrypted with the editor's app key. Back up both before applying. Deploy the two patch sets together, because each depends on the other. `APPLY-PATCHES.md` covers the order, settings and checks.

I stopped my helper scripts; the lab containers are still running, bound to localhost only. Files are in `/tmp/claude-0/s/141939399410/scratchpad/run/`; the bundle has no lab secrets in it:
- INTEGRATION-REPORT-v2.md
- patches/APPLY-PATCHES.md
- patches/m3u-editor/
- patches/m3u-proxy/
- evidence-lab/results-table-final.md
- deliverables-security-fixes.tar.gz
