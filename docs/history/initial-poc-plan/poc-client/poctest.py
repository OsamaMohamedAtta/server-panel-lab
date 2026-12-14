"""Automated PoC tests for m3u-editor + m3u-proxy: Live, Movies (VOD) and Series.

Runs inside the compose "backend" network:
    docker compose run --rm poc-client <command>

Commands:
    status      origin connection counters + proxy streams (read-only)
    preflight   viewer logins work, live/movie/series content visible, system idle
    content     A: categories, metadata, stream IDs, formats, byte-exact playback, seek
    shared      Phase 3: two accounts on one LIVE channel (upstream count, handoff)
    limits      Phase 4: per-account limits on LIVE [--stop-oldest]
    vod         B+C: simultaneous Live/Movie/Episode playback, seek, pause, disconnect
    vodlimits   C: per-account limits and attribution for Movies and Episodes [--provider-limit]
    xtream      Phase 5: Xtream login, playlist, EPG, wrong password, reported expiry
    expiry      Phase 5: hold a stream open for viewer C across its expiry time
    load        D: N simulated viewers (mixed live/VOD) to measure CPU/RAM with docker stats
    all         preflight + content + shared + limits + vod + vodlimits + xtream

Each check prints CORRECT (what a sound product must do), PREDICTED (what the
source review predicts for editor v0.14.9 / proxy v0.5.3) and OBSERVED.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

EDITOR = "http://m3u-editor:36400"
PROXY = "http://m3u-proxy:38085"
ORIGIN = "http://test-origin:8080"
TOKEN = os.environ.get("M3U_PROXY_TOKEN", "")
ACC = {k: (os.environ.get(f"VIEWER_{k}_USER", ""), os.environ.get(f"VIEWER_{k}_PASS", ""))
       for k in ("A", "B", "C", "D", "L")}
PROVIDER_CREDS = "synthetic-test-only"  # the fake provider's password; must never leak to viewers

LIVE_NAMES = {"ch1": "POC Channel 1", "ch2": "POC Channel 2", "ch3": "POC Channel 3"}
LIVE_PID = {"ch1": 1, "ch2": 2, "ch3": 3}
MOVIES = {"A": ("POC Movie A", 1001, "mp4"), "B": ("POC Movie B", 1002, "mkv"),
          "C": ("POC Movie C", 1003, "ts"), "D": ("POC Movie D", 1004, "m3u8")}
EPISODES = {  # key -> (series name, season, episode, provider id)
    "SA1": ("POC Series A", 1, 1, 3101), "SA2": ("POC Series A", 1, 2, 3102),
    "SB1": ("POC Series B", 1, 1, 3201), "SB2": ("POC Series B", 1, 2, 3202),
    "SB3": ("POC Series B", 1, 3, 3203), "SB21": ("POC Series B", 2, 1, 3211),
}
PLAY_RATE = 250_000  # bytes/s a simulated player reads at (~2x the 1.1 Mbps test bitrate)

RESULTS = []


# ---------------------------------------------------------------- HTTP helpers
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


NOREDIR = urllib.request.build_opener(_NoRedirect)


def get_json(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read() or b"null")


def get_text(url, timeout=30):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read().decode(errors="replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), url


def origin_stats():
    return get_json(f"{ORIGIN}/stats")[1]


def origin_opened(key):
    return origin_stats()["opened_total"].get(key, 0)


def origin_active(key=None):
    act = origin_stats()["active"]
    return act.get(key, 0) if key else sum(act.values())


def opened_snapshot():
    return dict(origin_stats()["opened_total"])


def opened_delta(base, keys):
    now = origin_stats()["opened_total"]
    return {k: now.get(k, 0) - base.get(k, 0) for k in keys}


def origin_verify(kind, pid, start):
    return get_json(f"{ORIGIN}/verify?kind={kind}&id={pid}&start={start}")[1]


def proxy_streams():
    _, data = get_json(f"{PROXY}/streams", {"X-API-Token": TOKEN})
    return data.get("streams", []) if isinstance(data, dict) else []


_LIVE_BY_PID = {v: k for k, v in LIVE_PID.items()}


def stream_key(s):
    """Map a proxy stream to the origin's counter key (live:ch1, movie:1001, episode:3201)."""
    m = re.search(r"/(live|movie|series)/[^/]+/[^/]+/(\d+)\.",
                  f"{s.get('original_url', '')} {s.get('current_url', '')}")
    if not m:
        return None
    kind, pid = m[1], int(m[2])
    if kind == "live":
        return f"live:{_LIVE_BY_PID.get(pid, pid)}"
    return f"{'movie' if kind == 'movie' else 'episode'}:{pid}"


def proxy_streams_for(key):
    return [s for s in proxy_streams() if stream_key(s) == key]


def player_api(acc, action=None, password=None, **extra):
    user, pw = ACC[acc]
    q = {"username": user, "password": password if password is not None else pw, **extra}
    if action:
        q["action"] = action
    try:
        return get_json(f"{EDITOR}/player_api.php?" + urllib.parse.urlencode(q), timeout=60)
    except urllib.error.HTTPError as e:
        return e.code, None


def record(test, correct, predicted, observed):
    if observed == correct:
        verdict = "OK"
    elif observed == predicted:
        verdict = "BUG CONFIRMED"
    else:
        verdict = "UNEXPECTED — investigate"
    RESULTS.append((test, correct, predicted, observed, verdict))
    print(f"  [{verdict}] {test}\n      correct={correct!r} predicted={predicted!r} observed={observed!r}")


def observe(test, observed):
    """For behaviour that is documented rather than judged."""
    RESULTS.append((test, None, None, observed, "OBSERVED"))
    print(f"  [OBSERVED] {test}: {observed!r}")


def info(msg):
    print(f"  · {msg}")


# ---------------------------------------------------------------- content lookup (editor IDs)
_ids = {}


def ids():
    """Editor-side IDs for every test title, as viewer A sees them via the Xtream API."""
    if _ids:
        return _ids
    _, live = player_api("A", "get_live_streams")
    for s in live or []:
        for k, n in LIVE_NAMES.items():
            if s.get("name") == n:
                _ids[("live", k)] = (s["stream_id"], "ts")
    _, vod = player_api("A", "get_vod_streams")
    for s in vod or []:
        for k, (n, _pid, _ext) in MOVIES.items():
            if s.get("name") == n:
                _ids[("movie", k)] = (s["stream_id"], s.get("container_extension"))
    _, series = player_api("A", "get_series")
    for s in series or []:
        _, detail = player_api("A", "get_series_info", series_id=s.get("series_id"))
        for season, eps in ((detail or {}).get("episodes") or {}).items():
            for ep in eps:
                for k, (sn, se, en, _pid) in EPISODES.items():
                    if s.get("name") == sn and int(season) == se and int(ep.get("episode_num", -1)) == en:
                        _ids[("episode", k)] = (ep["id"], ep.get("container_extension"))
    missing = [("live", k) for k in LIVE_NAMES] + [("movie", k) for k in MOVIES] + \
              [("episode", k) for k in EPISODES]
    missing = [m for m in missing if m not in _ids]
    if missing:
        sys.exit(f"Not visible to viewer A via Xtream API: {missing} (see TEST-PLAN §5)")
    return _ids


def play_url(acc, kind, key):
    user, pw = ACC[acc]
    sid, ext = ids()[(kind, key)]
    path = {"live": "live", "movie": "movie", "episode": "series"}[kind]
    return f"{EDITOR}/{path}/{user}/{pw}/{sid}.{ext or 'ts'}"


def origin_key(kind, key):
    if kind == "live":
        return f"live:{key}"
    if kind == "movie":
        return f"movie:{MOVIES[key][1]}"
    return f"episode:{EPISODES[key][3]}"


# ---------------------------------------------------------------- simulated player
class Viewer(threading.Thread):
    """One simulated player. Reads at PLAY_RATE (like a buffering player), can
    start at a byte offset (seek), pause without closing the socket, and records
    stalls (time blocked waiting for data), bytes and the sha256 of its first 64 KiB."""

    def __init__(self, label, url, ua, range_start=None, rate=PLAY_RATE):
        super().__init__(daemon=True)
        self.label, self.url, self.ua = label, url, ua
        self.range_start, self.rate = range_start, rate
        self.status = self.error = self.final_url = self.content_range = None
        self.samples, self.stalls = [], []  # (t, total) ; (t, blocked_seconds)
        self.first64 = bytearray()
        self.total = 0
        self.ended_at = None
        self._halt = threading.Event()
        self._paused = threading.Event()
        self._first = threading.Event()

    @classmethod
    def of(cls, acc, kind, key, tag="", range_start=None):
        return cls(f"{acc}{tag}:{kind}:{key}", play_url(acc, kind, key),
                   f"PoC-Player-{acc}{tag}/1.0", range_start=range_start)

    def run(self):
        headers = {"User-Agent": self.ua}
        if self.range_start is not None:
            headers["Range"] = f"bytes={self.range_start}-"
        try:
            resp = urllib.request.urlopen(urllib.request.Request(self.url, headers=headers), timeout=30)
        except urllib.error.HTTPError as e:
            self.status, self.error = e.code, e.read()[:160].decode(errors="replace")
            self._first.set()
            return
        except Exception as e:  # noqa: BLE001
            self.error = repr(e)
            self._first.set()
            return
        self.status, self.final_url = resp.status, resp.geturl()
        self.content_range = resp.headers.get("Content-Range")
        t_start = time.time()
        try:
            while not self._halt.is_set():
                if self._paused.is_set():
                    time.sleep(0.2)
                    t_start = time.time() - self.total / self.rate if self.rate else t_start
                    continue
                t0 = time.time()
                chunk = resp.read(16384)
                now = time.time()
                if not chunk:
                    self.error = "stream ended (EOF)"
                    break
                self.stalls.append((now, now - t0))
                self.total += len(chunk)
                if len(self.first64) < 65536:
                    self.first64 += chunk[: 65536 - len(self.first64)]
                self.samples.append((now, self.total))
                self._first.set()
                if self.rate:
                    ahead = self.total / self.rate - (now - t_start)
                    if ahead > 0:
                        self._halt.wait(ahead)
        except Exception as e:  # noqa: BLE001
            self.error = f"read error: {e!r}"
        finally:
            self.ended_at = time.time()
            self._first.set()
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass

    def start_and_wait(self, timeout=30):
        self.start()
        self._first.wait(timeout)
        return self

    def alive(self):
        return self.status in (200, 206) and bool(self.samples) and self.ended_at is None

    def pause(self):
        self._paused.set()

    def resume(self):
        self._paused.clear()

    def stop(self):
        self._halt.set()
        self.join(5)

    def bytes_between(self, t0, t1):
        before = [b for t, b in self.samples if t <= t0]
        upto = [b for t, b in self.samples if t <= t1]
        return (upto[-1] if upto else 0) - (before[-1] if before else 0)

    def max_stall_after(self, t0):
        s = [b for t, b in self.stalls if t >= t0]
        return round(max(s), 2) if s else None

    def sha64(self):
        return hashlib.sha256(bytes(self.first64)).hexdigest()


def flowing(v, t0, t1, min_kib):
    """True when v received >= min_kib between t0 and t1 and never stalled >= 3 s."""
    return bool(v.alive() and v.bytes_between(t0, t1) // 1024 >= min_kib
                and (v.max_stall_after(t0) or 0) < 3)


def wait_idle(limit=150):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if origin_active() == 0 and not proxy_streams():
                return round(time.time() - t0, 1)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(3)
    return None


def need_idle():
    if wait_idle() is None:
        sys.exit("System did not become idle within 150 s (streams still open). Run 'status'.")


def stop_all(*viewers):
    for v in viewers:
        if v:
            v.stop()


# ---------------------------------------------------------------- commands
def cmd_status(_):
    print(json.dumps(origin_stats(), indent=1))
    for s in proxy_streams():
        print(json.dumps({"key": stream_key(s), **{k: s.get(k) for k in (
            "stream_id", "stream_type", "client_count", "active_clients", "metadata")}}, indent=1))


def cmd_preflight(_):
    print("PREFLIGHT")
    for acc in ("A", "B", "C", "D"):
        if not all(ACC[acc]):
            sys.exit(f"VIEWER_{acc}_USER / _PASS missing from .env")
        code, data = player_api(acc)
        auth = (data or {}).get("user_info", {}).get("auth") if isinstance(data, dict) else None
        info(f"viewer {acc}: HTTP {code}, user_info.auth={auth}")
        if str(auth) != "1":
            sys.exit(f"Viewer {acc} cannot log in — check TEST-PLAN §5.")
    for k, v in sorted(ids().items()):
        info(f"{k[0]:<8} {k[1]:<5} editor id={v[0]} ext={v[1]}")
    info(f"idle after {wait_idle()} s")


def cmd_content(_):
    print("A — CONTENT: import, categories, metadata, IDs, formats")
    leaks = []

    def scan(name, obj):
        if PROVIDER_CREDS in json.dumps(obj):
            leaks.append(name)
        return obj

    _, lc = player_api("A", "get_live_categories")
    _, ls = player_api("A", "get_live_streams")
    scan("live", (lc, ls))
    record("A1 live channels listed", 3, 3, sum(1 for s in ls or [] if s.get("name") in LIVE_NAMES.values()))

    _, vc = player_api("A", "get_vod_categories")
    _, vs = player_api("A", "get_vod_streams")
    scan("vod", (vc, vs))
    cat_names = {str(c.get("category_id")): c.get("category_name") for c in vc or []}
    record("A2 movie categories present", True, True,
           {"POC Movies", "POC Movies (other formats)"} <= set(cat_names.values()))
    for k, (name, _pid, ext) in MOVIES.items():
        s = next((x for x in vs or [] if x.get("name") == name), None)
        if not s:
            record(f"A2 {name} listed", True, True, False)
            continue
        good = (str(s.get("stream_id", "")).isdigit() and bool(s.get("stream_icon"))
                and cat_names.get(str(s.get("category_id"))) is not None)
        record(f"A2 {name}: stream_id, poster, category present", True, True, good)
        record(f"A2 {name}: container_extension", ext, ext, s.get("container_extension"))
    sid_b = ids()[("movie", "B")][0]
    _, vi = player_api("A", "get_vod_info", vod_id=sid_b)
    scan("vod_info", vi)
    inf, md = (vi or {}).get("info") or {}, (vi or {}).get("movie_data") or {}
    record("A3 get_vod_info: plot, duration, poster", True, True,
           bool(inf.get("plot")) and str(inf.get("duration_secs", "")) in ("360", "360.0")
           and bool(inf.get("movie_image") or inf.get("cover_big")))
    record("A3 get_vod_info: movie_data.stream_id matches list", str(sid_b), str(sid_b), str(md.get("stream_id")))

    _, sc = player_api("A", "get_series_categories")
    _, ss = player_api("A", "get_series")
    scan("series", (sc, ss))
    record("A4 series category present", True, True, "POC Series" in {c.get("category_name") for c in sc or []})
    record("A4 two series listed with cover+plot", 2, 2,
           sum(1 for s in ss or [] if s.get("name", "").startswith("POC Series") and s.get("cover") and s.get("plot")))
    sb = next((s for s in ss or [] if s.get("name") == "POC Series B"), {})
    _, si = player_api("A", "get_series_info", series_id=sb.get("series_id"))
    scan("series_info", si)
    eps = (si or {}).get("episodes") or {}
    record("A5 Series B seasons/episodes", {"1": 3, "2": 1}, {"1": 3, "2": 1},
           {str(k): len(v) for k, v in eps.items()})
    flat = [e for v in eps.values() for e in v]
    record("A5 episode ids unique", True, True, len({e.get("id") for e in flat}) == len(flat) > 0)
    record("A5 episodes have ext, duration, image", True, True, all(
        e.get("container_extension") == "mp4" and str((e.get("info") or {}).get("duration_secs")) in ("180", "180.0")
        and (e.get("info") or {}).get("movie_image") for e in flat) and bool(flat))

    user, pw = ACC["A"]
    code, m3u, _ = get_text(f"{EDITOR}/get.php?" + urllib.parse.urlencode(
        {"username": user, "password": pw, "type": "m3u_plus", "output": "ts"}), timeout=60)
    if PROVIDER_CREDS in m3u:
        leaks.append("get.php")
    observe("A6 get.php includes", {"live": "/live/" in m3u, "movies": "/movie/" in m3u, "series": "/series/" in m3u})
    record("A6 provider credentials never exposed to viewers", [], [], leaks)

    print("  -- playback through editor -> proxy -> origin, byte-exact check")
    need_idle()
    for k, (name, pid, ext) in MOVIES.items():
        if ext == "m3u8":
            continue
        need_idle()  # same account each time: let the previous stream close first
        v = Viewer.of("A", "movie", k).start_and_wait()
        time.sleep(2)
        exact = v.sha64() == origin_verify("movie", pid, 0)["sha256"]
        record(f"A7 {name} ({ext}) plays byte-exact via proxy", True, True, bool(v.status in (200, 206) and exact))
        info(f"{name}: HTTP {v.status}, via {urllib.parse.urlparse(v.final_url or '').path[:40]}")
        v.stop()
    for ek in ("SA1", "SB21"):
        need_idle()
        v = Viewer.of("A", "episode", ek).start_and_wait()
        time.sleep(2)
        exact = v.sha64() == origin_verify("episode", EPISODES[ek][3], 0)["sha256"]
        record(f"A7 episode {ek} plays byte-exact via proxy", True, True, bool(v.status in (200, 206) and exact))
        v.stop()

    need_idle()
    # HLS VOD (Movie D). The editor forces VOD to /stream/ (M3uProxyService.php:1780-1785)
    # while the proxy classifies .m3u8 as HLS-not-VOD (stream_manager.py:875).
    code, body, final = get_text(play_url("A", "movie", "D"))
    seg_ok = None
    if body.lstrip().startswith("#EXTM3U"):
        seg = next((ln for ln in body.splitlines() if ln and not ln.startswith("#")), None)
        if seg:
            seg_code, _b, _u = get_text(urllib.parse.urljoin(final, seg))
            seg_ok = seg_code in (200, 206)
    record("A8 HLS movie (m3u8): playlist served AND its first segment loads", True, False, bool(seg_ok))
    info(f"Movie D: HTTP {code}, final {urllib.parse.urlparse(final).path[:50]}, segment ok={seg_ok}")

    need_idle()
    pid = MOVIES["A"][1]
    size = origin_verify("movie", pid, 0)["size"]
    off = size // 2
    v = Viewer.of("A", "movie", "A", range_start=off).start_and_wait()
    time.sleep(2)
    record("A9 seek (Range) on Movie A returns 206 + exact bytes", True, True,
           bool(v.status == 206 and v.sha64() == origin_verify("movie", pid, off)["sha256"]))
    info(f"Content-Range {v.content_range}")
    v.stop()
    need_idle()
    epid = EPISODES["SB3"][3]
    off = origin_verify("episode", epid, 0)["size"] * 3 // 4
    v = Viewer.of("A", "episode", "SB3", range_start=off).start_and_wait()
    time.sleep(2)
    record("A9 seek (Range) on episode returns 206 + exact bytes", True, True,
           bool(v.status == 206 and v.sha64() == origin_verify("episode", epid, off)["sha256"]))
    v.stop()

    need_idle()
    try:
        r = NOREDIR.open(urllib.request.Request(play_url("A", "movie", "A"), method="HEAD"), timeout=20)
        loc, code1 = None, r.status
    except urllib.error.HTTPError as e:
        loc, code1 = e.headers.get("Location"), e.code
    head_info = {"editor": code1}
    if loc:
        try:
            with urllib.request.urlopen(urllib.request.Request(loc, method="HEAD"), timeout=20) as r:
                head_info.update(proxy=r.status, length=r.headers.get("Content-Length"),
                                 ranges=r.headers.get("Accept-Ranges"))
        except urllib.error.HTTPError as e:
            head_info["proxy"] = e.code
    observe("A10 HEAD on a movie (editor -> proxy)", head_info)
    need_idle()


def cmd_shared(_):
    print("PHASE 3 — shared LIVE stream")
    need_idle()
    base = origin_opened("live:ch1")
    a = Viewer.of("A", "live", "ch1").start_and_wait()
    time.sleep(5)
    b = Viewer.of("B", "live", "ch1").start_and_wait()
    time.sleep(15)
    now = time.time()
    ps = proxy_streams_for("live:ch1")
    record("3.1 upstream connections for 2 viewers on ch1", 1, 1, origin_opened("live:ch1") - base)
    record("3.2 proxy streams for ch1", 1, 1, len(ps))
    record("3.3 proxy client_count on ch1", 2, 2, ps[0].get("client_count") if ps else None)
    for v in (a, b):
        record(f"3.4 {v.label} receiving", True, True, flowing(v, now - 10, now, 400))
    t_stop = time.time()
    a.stop()
    time.sleep(20)
    record("3.5 B keeps receiving after A (upstream reader) leaves", True, True,
           flowing(b, t_stop, t_stop + 20, 1000))
    record("3.7 upstream re-opened during handoff", 0, 0, origin_opened("live:ch1") - base - 1)
    a2 = Viewer.of("A", "live", "ch1", "2").start_and_wait()
    time.sleep(8)
    t2 = time.time()
    a2.stop()
    time.sleep(10)
    record("3.8 B unaffected when a subscriber leaves", True, True, flowing(b, t2, t2 + 10, 400))
    b.stop()
    waited = wait_idle()
    record("3.9 upstream closed after last viewer left", True, True, waited is not None)
    info(f"upstream closed {waited} s after last viewer left")


def cmd_limits(args):
    print("PHASE 4 — per-account limits on LIVE (A and B: max_connections=1)")
    need_idle()
    a1 = Viewer.of("A", "live", "ch1").start_and_wait()
    a2 = Viewer.of("A", "live", "ch2").start_and_wait()
    record("4.0 same account, 2nd channel refused", 503, 503, a2.status)
    stop_all(a1, a2)

    need_idle()
    a = Viewer.of("A", "live", "ch1").start_and_wait()
    time.sleep(4)
    b = Viewer.of("B", "live", "ch1").start_and_wait()
    time.sleep(4)
    record("4.1 B may join the shared channel", 200, 200, b.status)
    tags = [s.get("metadata", {}).get("playlist_auth_id") for s in proxy_streams_for("live:ch1")]
    info(f"ch1 playlist_auth_id tags={tags} (only A's id expected: BUG-2)")
    b2 = Viewer.of("B", "live", "ch2").start_and_wait()
    record("4.2 B's 2nd concurrent stream refused", 503, 200, b2.status)
    b2.stop()
    time.sleep(5)
    a.stop()
    time.sleep(8)
    a3 = Viewer.of("A", "live", "ch3").start_and_wait()
    record("4.3 A (watching nothing) may start ch3", 200, 503, a3.status)
    record("4.3b B unaffected by A's request", True, True, b.alive())
    a3.stop()
    if args.stop_oldest:
        time.sleep(5)
        a4 = Viewer.of("A", "live", "ch3", "x").start_and_wait()
        time.sleep(10)
        record("4.4 B survives A's stop-oldest eviction", True, False, b.alive())
        a4.stop()
    b.stop()

    need_idle()
    d1 = Viewer.of("A", "live", "ch1", "-dev1").start_and_wait()
    time.sleep(4)
    d2 = Viewer.of("A", "live", "ch1", "-dev2").start_and_wait()
    record("4.5 2nd device of max_connections=1 account refused", 503, 200, d2.status)
    if d1.final_url and "/m3u-proxy/" in d1.final_url:
        anon = Viewer("anonymous", d1.final_url, "Anonymous/1.0").start_and_wait()
        record("4.6 proxy URL without credentials refused", 401, 200, anon.status)
        anon.stop()
    stop_all(d1, d2)


def run_pair(title, first, second, min_kib=1500, seconds=20):
    """Two viewers on two different titles at the same time; both must flow without stalls."""
    need_idle()
    base = opened_snapshot()
    va = Viewer.of(*first).start_and_wait()
    vb = Viewer.of(*second).start_and_wait()
    time.sleep(seconds)
    now = time.time()
    for v, spec in ((va, first), (vb, second)):
        record(f"{title}: {v.label} flowing (>= {min_kib} KiB / {seconds}s, no stall >= 3 s)",
               True, True, flowing(v, now - seconds + 3, now, min_kib * (seconds - 3) // seconds))
    keys = {origin_key(f[1], f[2]) for f in (first, second)}
    record(f"{title}: one upstream connection per title", {k: 1 for k in keys}, {k: 1 for k in keys},
           opened_delta(base, keys))
    stop_all(va, vb)


def cmd_vod(_):
    print("B/C — simultaneous playback and VOD connection behaviour")
    run_pair("B1 live + movie", ("A", "live", "ch1"), ("B", "movie", "A"))
    run_pair("B2 live + episode", ("A", "live", "ch1"), ("B", "episode", "SA1"))
    run_pair("B3 two different movies", ("A", "movie", "A"), ("B", "movie", "B"))
    run_pair("B4 two different episodes", ("A", "episode", "SA1"), ("B", "episode", "SB3"))

    print("  -- B5 same movie, two viewers, different positions")
    need_idle()
    pid = MOVIES["A"][1]
    size = origin_verify("movie", pid, 0)["size"]
    base = origin_opened(f"movie:{pid}")
    x = Viewer.of("A", "movie", "A").start_and_wait()
    y = Viewer.of("B", "movie", "A", range_start=size // 2).start_and_wait()
    time.sleep(15)
    now = time.time()
    record("B5 upstream connections for 2 viewers of the same movie (independent)", 2, 2,
           origin_opened(f"movie:{pid}") - base)
    record("B5 proxy streams for the movie (one stream, two clients)", 1, 1, len(proxy_streams_for(f"movie:{pid}")))
    record("B5 viewer at 50% gets the right bytes", True, True,
           y.sha64() == origin_verify("movie", pid, size // 2)["sha256"])
    record("B5 both flowing", [True, True], [True, True],
           [flowing(x, now - 10, now, 1500), flowing(y, now - 10, now, 1500)])

    print("  -- C: pause X for 40 s (socket open, not reading); Y must be unaffected")
    t_p = time.time()
    x.pause()
    time.sleep(40)
    now = time.time()
    record("C1 Y unaffected while X paused", True, True, flowing(y, t_p, now, 5000))
    x.resume()
    before = x.total
    time.sleep(8)
    observe("C1b X after 40 s pause (proxy CLIENT_TIMEOUT=10 s, LIVE/VOD chunk timeouts)",
            {"resumed_bytes": x.total - before, "error": x.error})

    print("  -- C: X seeks to 80% (new Range request via the Xtream URL)")
    x.stop()
    t_s = time.time()
    x2 = Viewer.of("A", "movie", "A", "-seek", range_start=size * 8 // 10).start_and_wait()
    time.sleep(6)
    record("C2 seek returns 206 + exact bytes", True, True,
           bool(x2.status == 206 and x2.sha64() == origin_verify("movie", pid, size * 8 // 10)["sha256"]))
    record("C2 Y unaffected by X's seek", True, True, flowing(y, t_s, time.time(), 1000))
    info(f"origin connections opened for the movie so far: {origin_opened(f'movie:{pid}') - base}")

    print("  -- C: X disconnects; Y continues")
    t_d = time.time()
    x2.stop()
    time.sleep(10)
    record("C3 Y continues after X disconnects", True, True, flowing(y, t_d, time.time(), 1500))
    stale_url = y.final_url
    y.stop()

    print("  -- C: resume after a long pause using the cached proxy URL (players that cache redirects)")
    time.sleep(45)  # longer than CLIENT_TIMEOUT (10 s) + STREAM_TIMEOUT (15 s)
    code = None
    if stale_url:
        try:
            req = urllib.request.Request(stale_url, headers={"Range": f"bytes={size // 3}-"})
            with urllib.request.urlopen(req, timeout=20) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
    observe("C4 cached proxy URL 45 s after the last viewer left (404 = player must go back to /movie/...)", code)
    v = Viewer.of("B", "movie", "A", "-again", range_start=size // 3).start_and_wait()
    record("C4b resume via the original Xtream URL works", 206, 206, v.status)
    v.stop()

    print("  -- B6 the 4-viewer mix: A live, B Movie A, C Series B S01E03, D Movie B")
    need_idle()
    base = opened_snapshot()
    vs = [Viewer.of("A", "live", "ch1").start_and_wait(),
          Viewer.of("B", "movie", "A").start_and_wait(),
          Viewer.of("C", "episode", "SB3").start_and_wait(),
          Viewer.of("D", "movie", "B").start_and_wait()]
    time.sleep(30)
    now = time.time()
    record("B6 all four flowing for 30 s", [True] * 4, [True] * 4, [flowing(v, now - 25, now, 1500) for v in vs])
    record("B6 upstream connections", {"live:ch1": 1, "movie:1001": 1, "episode:3203": 1, "movie:1002": 1},
           {"live:ch1": 1, "movie:1001": 1, "episode:3203": 1, "movie:1002": 1},
           opened_delta(base, ("live:ch1", "movie:1001", "episode:3203", "movie:1002")))
    t_d = time.time()
    vs[1].stop()
    time.sleep(10)
    record("B6 others continue after B disconnects", [True] * 3, [True] * 3,
           [flowing(v, t_d, time.time(), 800) for v in (vs[0], vs[2], vs[3])])
    stop_all(*vs)


def cmd_vodlimits(args):
    print("C — per-account limits for Movies and Episodes (A, B: max_connections=1)")
    need_idle()
    a1 = Viewer.of("A", "movie", "A").start_and_wait()
    a2 = Viewer.of("A", "movie", "B").start_and_wait()
    record("V1 same account, 2nd movie refused", 503, 503, a2.status)
    a3 = Viewer.of("A", "episode", "SA1").start_and_wait()
    record("V1b same account, episode while watching a movie refused", 503, 503, a3.status)
    stop_all(a1, a2, a3)

    need_idle()
    a1 = Viewer.of("A", "live", "ch1").start_and_wait()
    a2 = Viewer.of("A", "movie", "A").start_and_wait()
    record("V2 live and VOD share one limit (live then movie refused)", 503, 503, a2.status)
    stop_all(a1, a2)

    need_idle()
    pid = MOVIES["A"][1]
    base = origin_opened(f"movie:{pid}")
    a = Viewer.of("A", "movie", "A").start_and_wait()
    time.sleep(4)
    b = Viewer.of("B", "movie", "A").start_and_wait()
    time.sleep(4)
    record("V3 B may watch the same movie", True, True, b.status in (200, 206))
    record("V3 real upstream connections for that movie", 2, 2, origin_opened(f"movie:{pid}") - base)
    tags = [s.get("metadata", {}).get("playlist_auth_id") for s in proxy_streams_for(f"movie:{pid}")]
    info(f"movie A proxy streams={len(tags)} tags={tags} (one stream, A's id only: B uncharged)")
    b2 = Viewer.of("B", "episode", "SB1").start_and_wait()
    record("V3b B (watching movie A) is refused a 2nd title", 503, 200, b2.status)
    b2.stop()
    time.sleep(4)
    a.stop()
    time.sleep(8)
    a2 = Viewer.of("A", "movie", "B").start_and_wait()
    record("V3c A (stopped watching) may start Movie B", 200, 503, a2.status)
    stop_all(a2, b)

    need_idle()
    ep = EPISODES["SB2"][3]
    base = origin_opened(f"episode:{ep}")
    a = Viewer.of("A", "episode", "SB2").start_and_wait()
    time.sleep(4)
    b = Viewer.of("B", "episode", "SB2").start_and_wait()
    time.sleep(4)
    record("V4 episode path: B may watch the same episode", True, True, b.status in (200, 206))
    record("V4 real upstream connections for that episode", 2, 2, origin_opened(f"episode:{ep}") - base)
    b2 = Viewer.of("B", "movie", "B").start_and_wait()
    record("V4b B (watching that episode) is refused a 2nd title", 503, 200, b2.status)
    stop_all(a, b, b2)

    need_idle()
    print("  -- V5 counting between Range requests (players fetching VOD in pieces)")
    url = play_url("A", "movie", "A")
    for i in range(3):
        req = urllib.request.Request(url, headers={"Range": f"bytes={i * 2_000_000}-{i * 2_000_000 + 999_999}",
                                                   "User-Agent": "PoC-Chunked/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
        time.sleep(2)
    a2 = Viewer.of("A", "movie", "B").start_and_wait()
    observe("V5 2nd title requested 2 s after a completed Range piece (503 = still counted)", a2.status)
    a2.stop()

    if args.provider_limit:
        need_idle()
        print("  -- V6 [POC playlist 'Available Streams' = 1] provider capacity with VOD")
        base = origin_opened(f"movie:{pid}")
        a = Viewer.of("A", "movie", "A").start_and_wait()
        time.sleep(4)
        b = Viewer.of("B", "movie", "A").start_and_wait()
        time.sleep(4)
        record("V6 provider limit 1: 2nd viewer of same movie refused (needs a 2nd upstream)", 503, 200, b.status)
        observe("V6 real upstream connections to the provider", origin_opened(f"movie:{pid}") - base)
        stop_all(a, b)


def cmd_xtream(_):
    print("PHASE 5 — Xtream API")
    for acc in ("A", "B", "C", "D"):
        code, data = player_api(acc)
        ui = (data or {}).get("user_info", {}) if isinstance(data, dict) else {}
        exp = ui.get("exp_date")
        exp_h = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(exp))) if str(exp).isdigit() else exp
        info(f"{acc}: HTTP {code} auth={ui.get('auth')} max_connections={ui.get('max_connections')} exp_date={exp_h}")
        record(f"5.1 {acc} reports max_connections=1", "1", "1", str(ui.get("max_connections")))
    info("BUG-5 predicts every exp_date shows the provider's 2030-01-01, not the viewer's own expiry")
    code, data = player_api("A", password="wrong-password")
    auth = (data or {}).get("user_info", {}).get("auth") if isinstance(data, dict) else None
    record("5.2 wrong password rejected", "rejected", "rejected",
           "rejected" if code in (401, 403) or str(auth) == "0" or data in (None, [], {}) else "accepted")
    user, pw = ACC["A"]
    code, body, _ = get_text(f"{EDITOR}/get.php?" + urllib.parse.urlencode(
        {"username": user, "password": pw, "type": "m3u_plus", "output": "ts"}), timeout=60)
    record("5.3 get.php lists the 3 live channels", 3, 3,
           sum(n in body for n in LIVE_NAMES.values()) if code == 200 else code)
    code, body, _ = get_text(f"{EDITOR}/xmltv.php?" + urllib.parse.urlencode({"username": user, "password": pw}))
    info(f"xmltv.php: HTTP {code}, {len(body)} bytes")
    for kind, key in (("live", "ch2"), ("movie", "A"), ("episode", "SA2")):
        v = Viewer.of("A", kind, key).start_and_wait()
        time.sleep(5)
        record(f"5.4 {kind} plays via its Xtream URL", True, True, v.alive())
        v.stop()
        wait_idle()


def cmd_expiry(args):
    print("PHASE 5 — expiry enforcement for viewer C (live channel: never ends on its own)")
    need_idle()
    v = Viewer.of("C", "live", "ch2").start_and_wait()
    if not v.alive():
        sys.exit(f"C could not start (status {v.status}, {v.error}); already expired?")
    deadline = time.time() + args.max_wait * 60
    t_exp = None
    while time.time() < deadline:
        code, data = player_api("C")
        auth = (data or {}).get("user_info", {}).get("auth") if isinstance(data, dict) else None
        if str(auth) != "1":
            t_exp = time.time()
            info(f"C login refused at {time.strftime('%H:%M:%S')} (HTTP {code})")
            break
        time.sleep(20)
    if t_exp is None:
        v.stop()
        sys.exit("C did not expire within --max-wait minutes")
    record("5.5 expired login refused", True, True, True)
    time.sleep(60)
    record("5.6 already-open stream cut after expiry (within 60 s)", True, False, not v.alive())
    v.stop()
    n = Viewer.of("C", "episode", "SA1").start_and_wait()
    record("5.7 new request after expiry refused", True, True, n.status not in (200, 206))
    n.stop()


def cmd_load(args):
    """Mixed load from viewer account L (set Max Connections high, e.g. 200, for this account).
    Watch `docker stats` on the host while this runs."""
    print(f"D — LOAD: {args.viewers} viewers for {args.seconds}s at {PLAY_RATE // 1000} kB/s each")
    need_idle()
    plan = []
    for i in range(args.viewers):
        if i % 2 == 0:
            plan.append(("live", ["ch1", "ch2", "ch3"][i // 2 % 3]))
        elif i % 4 == 1:
            plan.append(("movie", ["A", "B", "C"][i // 4 % 3]))
        else:
            plan.append(("episode", list(EPISODES)[i // 4 % len(EPISODES)]))
    vs = []
    for i, (kind, key) in enumerate(plan):
        vs.append(Viewer.of("L", kind, key, f"-{i}").start_and_wait())
        time.sleep(0.3)
    t0 = time.time()
    time.sleep(args.seconds)
    t1 = time.time()
    ok = sum(1 for v in vs if flowing(v, t0, t1, (args.seconds * PLAY_RATE // 1024) // 2))
    st = origin_stats()["active"]
    observe("load: viewers flowing", f"{ok}/{len(vs)}")
    observe("load: upstream connections (live shared, VOD per viewer)", st)
    observe("load: statuses", sorted({str(v.status) for v in vs}))
    stop_all(*vs)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["status", "preflight", "content", "shared", "limits", "vod",
                                       "vodlimits", "xtream", "expiry", "load", "all"])
    p.add_argument("--stop-oldest", action="store_true", help="limits: also run 4.4")
    p.add_argument("--provider-limit", action="store_true", help="vodlimits: also run V6")
    p.add_argument("--max-wait", type=int, default=30, help="expiry: minutes to wait")
    p.add_argument("--viewers", type=int, default=20, help="load: number of viewers")
    p.add_argument("--seconds", type=int, default=120, help="load: duration")
    args = p.parse_args()
    if not TOKEN:
        sys.exit("M3U_PROXY_TOKEN missing (run via docker compose so .env is loaded)")
    cmds = {"status": [cmd_status], "preflight": [cmd_preflight], "content": [cmd_content],
            "shared": [cmd_shared], "limits": [cmd_limits], "vod": [cmd_vod],
            "vodlimits": [cmd_vodlimits], "xtream": [cmd_xtream], "expiry": [cmd_expiry],
            "load": [cmd_load],
            "all": [cmd_preflight, cmd_content, cmd_shared, cmd_limits, cmd_vod, cmd_vodlimits,
                    cmd_xtream]}[args.command]
    for c in cmds:
        c(args)
        print()
    if RESULTS:
        print("SUMMARY")
        for test, _c, _p, obs, verdict in RESULTS:
            print(f"  {verdict:<26} {test}  (observed={obs!r})")


if __name__ == "__main__":
    main()
