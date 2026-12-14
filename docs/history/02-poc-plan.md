# Phase 2: poc-plan

> Recovered verbatim from the working session (request and the answer given in chat). Kept as a historical record; the reports in `docs/` are the authoritative results.

## Request

Based on your evaluation, I want to move to the next stage: preparing a local proof-of-concept using m3u-editor and m3u-proxy.
Before doing anything, there are two important conditions:

1. Do not use these projects for commercial deployment unless their authors grant the necessary commercial permission or we confirm an appropriate license.
2. Do not use or connect any personal IPTV subscription or provider credentials. Use only a legal, freely licensed test stream.

Please investigate and prepare the following:
Phase 1 — Local deployment

* Verify the official Docker Compose configuration.
* Identify all required environment variables.
* Explain the purpose of PostgreSQL, Redis, m3u-editor and m3u-proxy.
* Prepare a safe local Docker deployment.
* Keep the proxy management port private.
* Use secure random passwords and tokens.
* Do not expose services publicly.

Phase 2 — Test accounts
Explain how to:

* Import a test M3U playlist.
* Create 3 separate viewer accounts.
* Assign different usernames and passwords.
* Set max_connections = 1 for each account.
* Set different expiry dates.

Phase 3 — Shared stream test
Create a reproducible test for two different accounts watching the same channel simultaneously.
Verify:

* How many upstream connections are actually opened.
* Whether both viewers receive the stream correctly.
* What happens when one viewer disconnects.
* Whether the remaining viewer continues without interruption.

Phase 4 — Account isolation and limits
This is particularly important.
Test whether two accounts watching the same shared channel are counted correctly against their individual max_connections limits.
Investigate whether the shared stream metadata/tag mechanism causes one account's connection to be incorrectly attributed to another account.
Do not assume the limits work correctly just because the setting exists.
Phase 5 — Xtream compatibility
Verify that a separate viewer account can log in through a compatible IPTV player using:

* Server URL
* Username
* Password

Test live channels and expiry enforcement.
Deliverables
Provide:

1. Exact deployment commands.
2. A safe docker-compose configuration.
3. A clear test checklist.
4. Expected results for each test.
5. Any known bugs or limitations.
6. A list of changes that would be needed for a future legally authorized commercial product.

Do not modify any repository, deploy anything, or connect to an external IPTV provider yet. First give me the complete plan and configuration for review.

## Answer

The plan and configuration are ready for your review. Nothing has been deployed, no repository was changed, and no external provider is involved.

The source code shows that **per-account limits will probably break when two accounts watch the same channel**. Phase 4 is built to prove or disprove that.

## The main finding (Phase 4)

In `app/Services/M3uProxyService.php` in the editor:

- **Joining a channel skips the limit check.** If the channel is already streaming, the editor hands the new viewer the existing stream's URL (lines 1315–1337) before checking their `max_connections` (line 1490). An account with a limit of 1 can watch two channels if someone else already started one of them.
- **A shared stream counts only against whoever started it.** The account ID is recorded once, when the stream is created. Accounts that join later are never charged. The account that started it stays charged even after leaving, so it can be refused a new channel while watching nothing.
- **"Stop oldest stream" can cut off other accounts.** It deletes the whole shared stream, which disconnects every viewer on it.
- **The proxy's playback URL works without credentials.** Anyone who has that URL can watch while the stream is running.

Other things the code shows and the tests will check:
- The expiry date sent to Xtream players is not the one you set for the viewer.
- Expiry only blocks new logins; a stream that is already playing keeps going.
- Viewer passwords are stored in plain text.
- The default admin login is `admin`/`admin`.

None of this has been run against the real images yet. The tests label each result as **OK**, **BUG CONFIRMED** or **UNEXPECTED**.

## What's in the package

- **Compose file** based on the authors' own `docker-compose.proxy.yml`, with these safety changes:
  - Only the editor's web page is published, on `127.0.0.1:36400`.
  - The proxy, Redis and test source are on an internal network with no internet access, so the proxy cannot reach any outside provider.
  - Each image is pinned to the exact version I reviewed.
  - Compose refuses to start without the generated secrets; there are no `changeme` defaults.
- **Secrets script:** creates `.env` with random passwords, the proxy token and the three viewer logins. It won't overwrite an existing file.
- **Test stream source:** generates a test pattern, tone and clock with ffmpeg, so there is no copyrighted content. It counts every upstream connection, which is how the shared-stream test measures the real number. I ran it here: the output was valid video and audio, and it opened exactly one connection per request.
- **Automated tests:** cover Phases 3–5. I checked that the script parses and tried its viewer simulation against the test source.
- **Test plan document:** deployment commands, a description of each component and environment variable, step-by-step account setup in the editor, the checklist with expected results, the bug list with file and line references, and the changes needed for a commercial product.

Two Phase 2 settings matter for valid results:
- **"Enable Stream Proxy" must be on.** Without it, players go straight to the source and no limits apply.
- **"Default login" must be set to Disabled.** Otherwise the owner login also opens the Xtream API.

## Limits of this review

- The authors' docs website was blocked by this session's network, so I used the docs inside the two repositories.
- I couldn't start the editor and proxy here without deploying them, so their actual behaviour is still a prediction. The first full run on your machine will confirm it.
- Testing on a phone or TV would mean opening the port to your local network, so I left that out.

Files are in `/tmp/claude-0/s/141939399410/scratchpad/poc/`:
- TEST-PLAN.md
- docker-compose.yml
- gen-env.sh
- test-origin/
- poc-client/

I can also turn the plan into a shareable page for others reviewing it.

Do you approve the plan as written, or do you want changes before you run it on your machine?
