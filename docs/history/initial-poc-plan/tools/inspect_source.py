#!/usr/bin/env python3
"""Read-only inspection of ONE Xtream-style source: what does it really expose?

Answers, with counts only, the questions that decide the import architecture:
  1. Does get.php?type=m3u_plus contain Live only, or also /movie/ and /series/ entries?
  2. Does player_api.php answer on the same host with the same account?
  3. Do get_vod_streams / get_series / get_vod_info / get_series_info return
     structured metadata, and which fields are actually filled (not invented)?
  4. Does xmltv.php answer (EPG)?

Privacy:
  * The URL is read from the environment variable SOURCE_URL or a hidden prompt,
    never from argv (keeps it out of shell history and `ps`).
  * Output never prints the host, username, password, titles or stream URLs:
    only counts, field names, extensions and URL *shapes* like /movie/<u>/<p>/<id>.mkv.
  * It makes a small, fixed number of GET requests (about 12), sequentially, with a delay,
    and downloads no media. It does not open any stream.

Usage (run it yourself, on your own machine, only against a source you are authorised to use):
    SOURCE_URL='http://HOST:PORT/get.php?username=U&password=P&type=m3u_plus&output=m3u8' \\
        python3 inspect_source.py
    python3 inspect_source.py           # prompts for the URL without echoing it
"""

import collections
import getpass
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

DELAY = float(os.environ.get("INSPECT_DELAY", "1.0"))  # seconds between requests
TIMEOUT = 60
UA = os.environ.get("INSPECT_UA", "inspect-source/1.0")
MAX_M3U_BYTES = 200 * 1024 * 1024


def fetch(url, limit=MAX_M3U_BYTES):
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read(limit)
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), b""
    except Exception as e:  # network errors: report the class only (message may contain the host)
        return None, type(e).__name__, b""


def shape(url, user, pw):
    """Reduce a URL to its shape: no host, no credentials, no ids."""
    p = urllib.parse.urlparse(url).path
    p = p.replace(f"/{urllib.parse.quote(user)}/", "/<u>/").replace(f"/{user}/", "/<u>/")
    p = p.replace(f"/{urllib.parse.quote(pw)}/", "/<p>/").replace(f"/{pw}/", "/<p>/")
    p = re.sub(r"/\d+(\.\w+)?$", lambda m: "/<id>" + (m[1] or ""), p)
    return p


def filled(obj, keys):
    """Which of these keys are present AND non-empty in obj."""
    out = {}
    for k in keys:
        v = obj.get(k) if isinstance(obj, dict) else None
        out[k] = "filled" if v not in (None, "", [], {}, "0", 0) else ("empty" if isinstance(obj, dict) and k in obj else "absent")
    return out


def main():
    src = os.environ.get("SOURCE_URL") or getpass.getpass("get.php URL (hidden): ")
    u = urllib.parse.urlparse(src.strip())
    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    user, pw = q.get("username", ""), q.get("password", "")
    if not (u.scheme in ("http", "https") and u.path.endswith("get.php") and user and pw):
        sys.exit("Expected an Xtream-style URL: http(s)://host:port/get.php?username=..&password=..&type=m3u_plus")
    base = f"{u.scheme}://{u.netloc}"
    auth = urllib.parse.urlencode({"username": user, "password": pw})
    print(f"source: scheme={u.scheme} port={u.port or 'default'} type={q.get('type')} output={q.get('output', '(unset)')}")
    print("(host, credentials, titles and URLs are intentionally not printed)\n")

    # ---- 1. M3U Plus content
    st, ct, body = fetch(src)
    print(f"[get.php] HTTP {st}  content-type={ct!r}  bytes={len(body)}")
    kinds, exts, shapes, tvg_types, groups = (collections.Counter() for _ in range(5))
    attrs = collections.Counter()
    entries, pending = 0, None
    for line in body.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            pending = line
            for a in re.findall(r'([\w-]+)="', line):
                attrs[a] += 1
            m = re.search(r'tvg-type="([^"]*)"', line)
            tvg_types[m[1] if m else "(none)"] += 1
            m = re.search(r'group-title="([^"]*)"', line)
            groups[m[1] if m else ""] += 1
        elif line and not line.startswith("#") and pending is not None:
            entries += 1
            path = urllib.parse.urlparse(line).path
            kind = next((k for k in ("live", "movie", "series", "timeshift") if f"/{k}/" in path), "other")
            kinds[kind] += 1
            exts[os.path.splitext(path)[1] or "(none)"] += 1
            shapes[shape(line, user, pw)] += 1
            pending = None
    print(f"  entries={entries}  distinct group-titles={len(groups)}")
    print(f"  by URL path kind: {dict(kinds)}")
    print(f"  by extension:     {dict(exts)}")
    print(f"  tvg-type values:  {dict(tvg_types)}")
    print(f"  EXTINF attributes present (count of entries): {dict(attrs)}")
    print("  URL shapes (top 8):")
    for s, n in shapes.most_common(8):
        print(f"    {n:7d}  {s}")

    # ---- 2. player_api on the same host/account
    def api(action=None, **extra):
        params = {"username": user, "password": pw}
        if action:
            params["action"] = action
        params.update(extra)
        st, ct, b = fetch(f"{base}/player_api.php?{urllib.parse.urlencode(params)}", 64 * 1024 * 1024)
        try:
            return st, json.loads(b)
        except Exception:
            return st, None

    print("\n[player_api.php]")
    st, info = api()
    ui = (info or {}).get("user_info", {}) if isinstance(info, dict) else {}
    print(f"  user_info: HTTP {st}  auth={ui.get('auth')}  status={ui.get('status')!r}  "
          f"max_connections={ui.get('max_connections')}  exp_date={'set' if ui.get('exp_date') else 'none'}  "
          f"allowed_output_formats={ui.get('allowed_output_formats')}")
    if str(ui.get("auth")) != "1":
        print("  -> player_api.php not usable with this account: the editor's Xtream playlist type will NOT work.")
        return

    results = {}
    for action in ("get_live_categories", "get_live_streams", "get_vod_categories", "get_vod_streams",
                   "get_series_categories", "get_series"):
        st, data = api(action)
        n = len(data) if isinstance(data, list) else (0 if data is None else f"non-list:{type(data).__name__}")
        results[action] = data if isinstance(data, list) else []
        print(f"  {action:22s} HTTP {st}  items={n}")

    vod = results["get_vod_streams"]
    if vod:
        print(f"  get_vod_streams fields: {filled(vod[0], ['stream_id', 'name', 'container_extension', 'stream_icon', 'category_id', 'rating', 'added', 'direct_source'])}")
        print(f"  container_extension across VOD: {dict(collections.Counter(str(v.get('container_extension') or '(none)') for v in vod))}")
        st, vi = api("get_vod_info", vod_id=vod[0].get("stream_id"))
        inf = (vi or {}).get("info", {}) if isinstance(vi, dict) else {}
        print(f"  get_vod_info (1 sample) HTTP {st}: {filled(inf, ['plot', 'genre', 'cast', 'director', 'releasedate', 'duration_secs', 'movie_image', 'tmdb_id'])}")
    ser = results["get_series"]
    if ser:
        print(f"  get_series fields: {filled(ser[0], ['series_id', 'name', 'cover', 'plot', 'genre', 'category_id', 'rating'])}")
        st, si = api("get_series_info", series_id=ser[0].get("series_id"))
        eps = (si or {}).get("episodes", {}) if isinstance(si, dict) else {}
        if isinstance(eps, list):  # some panels return a list of seasons
            eps = {str(i): v for i, v in enumerate(eps)}
        n_eps = sum(len(v) for v in eps.values()) if isinstance(eps, dict) else 0
        ep0 = next((v[0] for v in eps.values() if v), {}) if isinstance(eps, dict) else {}
        print(f"  get_series_info (1 sample) HTTP {st}: seasons={len((si or {}).get('seasons') or [])} "
              f"episode-lists={len(eps) if isinstance(eps, dict) else 0} episodes={n_eps}")
        if ep0:
            print(f"    episode fields: {filled(ep0, ['id', 'episode_num', 'season', 'title', 'container_extension'])}"
                  f"  info: {filled(ep0.get('info') or {}, ['duration_secs', 'plot', 'movie_image'])}")

    # ---- 3. EPG
    st, ct, b = fetch(f"{base}/xmltv.php?{auth}", 4 * 1024 * 1024)
    print(f"\n[xmltv.php] HTTP {st}  content-type={ct!r}  first 4 MiB: "
          f"channels={b.count(b'<channel ')}  programmes={b.count(b'<programme ')}")

    # ---- 4. verdict
    print("\nVerdict:")
    m3u_vod = kinds["movie"] + kinds["series"]
    print(f"  m3u_plus contains Movies/Series entries: {'YES' if m3u_vod else 'NO'} ({kinds['movie']} movie, {kinds['series']} series URLs)")
    print(f"  player_api provides VOD: {'YES' if vod else 'NO'}   Series: {'YES' if ser else 'NO'}")
    print("  -> " + ("Use ONE m3u-editor playlist of type 'Xtream API' with this host/port and account."
                     if (vod or ser or results["get_live_streams"]) else
                     "player_api returned no catalogue: only the M3U (Live-as-channels) path is possible."))


if __name__ == "__main__":
    main()
