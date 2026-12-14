# Notice: attribution, licence and restrictions

## Upstream works

This repository is built on two works by **Shaun Parkison (sparkison) and the m3ue contributors**:

| Work | Source | Version used | Licence |
|---|---|---|---|
| m3u-editor | https://github.com/m3ue/m3u-editor | v0.14.9, commit `fbcc1aeca539a63c3fcbab29c5bbdfc497c3e543` | CC BY-NC-SA 4.0 |
| m3u-proxy | https://github.com/m3ue/m3u-proxy | v0.5.3, commit `205c5de35aa232b00019a60bbb3292893e5af396` | CC BY-NC-SA 4.0 |

- Both are included unmodified as git submodules under `upstream/`, which keeps their full commit history and author attribution.
- Their licence files are copied verbatim to `licenses/m3u-editor-LICENSE` and `licenses/m3u-proxy-LICENSE`.
- The published Docker images used as build bases are `sparkison/m3u-editor:0.14.9` and `sparkison/m3u-proxy:0.5.3`, pinned by digest. They are pulled from Docker Hub and not redistributed here.

## Changes made in this repository (adaptations)

The files in `patches/` modify the upstream works. They are an **adaptation** in the sense of CC BY-NC-SA 4.0 §1(a). Each patch carries its own commit message describing the change.

Summary:
- **m3u-editor** (4 patches): playback sessions, hashed viewer passwords, admin hardening, a viewer login rate limit, and encrypted provider configuration.
- **m3u-proxy** (4 patches): per-viewer playback authorization, shared HLS upstream fetches, and redaction of tokens from logs.

The changes are not endorsed by the original authors.

## Licence of this repository

Everything in this repository is licensed under **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**: see `LICENSE`. This includes the patches, the lab files, scripts, tests and documentation. ShareAlike requires adaptations to carry the same licence.

### What this means

- **NonCommercial.** Neither the upstream works nor anything in this repository may be used for commercial purposes, i.e. use "primarily intended for or directed towards commercial advantage or monetary compensation" (§1(i)).
  - This rules out running a paid IPTV service, subscriptions, resale or reseller panels built on this code, unless the copyright holders grant separate written permission.
- **No commercial permission is claimed or implied.** The maintainers of this repository have **not** obtained commercial permission from the upstream authors.
  - Nothing here should be read as granting it.
  - Commercial use requires obtaining permission from the upstream authors first.
- **Attribution.** If you share this material or derived material, keep this notice and credit the upstream authors and sources listed above. State that changes were made, and link to the licence.
- **ShareAlike.** Adaptations you share must use CC BY-NC-SA 4.0 (or a later BY-NC-SA compatible licence).
- **No warranty.** The material is provided as-is (§5). The patches are lab-tested only; see `docs/INTEGRATION-REPORT-v2.md` §7 for the known unresolved issues.

## Content rules for this repository

- **Provider and stream content.** This repository contains no provider credentials, no customer data and no production playlists.
  - The only "provider" is the synthetic test origin in `lab/test-origin/`, which generates ffmpeg test patterns.
  - Its fixture login (`poc` / `synthetic-test-only`, host `http://test-origin:8080`) exists only on the lab's internal Docker network and is not a secret.
- **Secrets.** All real lab secrets are generated locally into `lab/.env` by `lab/gen-env.sh` and are git-ignored.
