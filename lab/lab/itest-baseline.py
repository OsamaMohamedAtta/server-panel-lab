#!/usr/bin/env python3
"""End-to-end integration tests: real m3u-editor + real m3u-proxy + synthetic Xtream provider.

Runs inside the lab network (poc-client container). Every measurement comes from the
running applications:
  upstream connections  -> test-origin /stats (the provider's own counters)
  viewer sessions       -> m3u-proxy /clients (per username)
  account-level count   -> m3u-proxy /streams/by-metadata?field=playlist_auth_id (the exact
                           query m3u-editor uses to enforce max_connections)
  playback data         -> bytes actually received, decoded with ffmpeg/ffprobe, and for
                           VOD a sha256 of the received bytes compared with the provider file
Results are written to /out/results.json and /out/phases.log.
"""
import hashlib, json, os, socket, struct, subprocess, sys, threading, time
import urllib.error, urllib.parse, urllib.request as U

E = "http://m3u-editor:36400"; PX = "http://m3u-proxy:38085"; OR = "http://test-origin:8080"
TOKEN = os.environ["M3U_PROXY_TOKEN"]
ACC = {k: (os.environ[f"VIEWER_{k}_USER"], os.environ[f"VIEWER_{k}_PASS"]) for k in "ABCDEL"}
AUTH_ID = {}  # filled from the editor (playlist_auth ids)
OUT = "/out"; os.makedirs(f"{OUT}/samples", exist_ok=True)
RATE = 250_000           # simulated player read rate, bytes/s (about 2x the 1.1 Mbps media)
PROVIDER_SECRETS = ["synthetic-test-only", "test-origin", "/poc/"]
RESULTS = json.load(open(f"{OUT}/results.json")) if os.path.exists(f"{OUT}/results.json") else []; PHASELOG = open(f"{OUT}/phases.log", "a")

def phase(name):
    line = f"{time.strftime('%H:%M:%S')} {name}"
    print(f"\n=== {line}", flush=True); PHASELOG.write(line + "\n"); PHASELOG.flush()

# ------------------------------------------------------------------ HTTP / measurement helpers
def pj(path):
    return json.load(U.urlopen(U.Request(PX + path, headers={"X-API-Token": TOKEN}), timeout=10))

def ostats():
    return json.load(U.urlopen(OR + "/stats", timeout=10))

def upstream(prefix=""):
    """Active upstream connections at the provider (live:chN, movie:ID, episode:ID)."""
    return {k: v for k, v in ostats()["active"].items() if v and k.startswith(prefix)}

def opened():
    return dict(ostats()["opened_total"])

def opened_delta(before):
    now = opened()
    return {k: now[k] - before.get(k, 0) for k in now if now[k] - before.get(k, 0)}

def sessions():
    """Viewer sessions per account username, as the proxy sees them."""
    out = {}
    for c in pj("/clients")["clients"]:
        if c.get("is_connected", True):
            out[c.get("username") or "?"] = out.get(c.get("username") or "?", 0) + 1
    return out

def acct_count(k):
    """What m3u-editor counts against max_connections for account k."""
    d = pj(f"/streams/by-metadata?field=playlist_auth_id&value={AUTH_ID[k]}&active_only=true")
    return d.get("total_matching", 0)

def user_api(k, action=None, pw=None, **kw):
    u, p = ACC[k]
    q = {"username": u, "password": pw or p}
    if action: q["action"] = action
    q.update(kw)
    try:
        r = U.urlopen(f"{E}/player_api.php?" + urllib.parse.urlencode(q), timeout=30)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def snapshot(label, accounts="ABCEL"):
    s = sessions()
    snap = {"label": label, "t": time.strftime("%H:%M:%S"), "upstream": upstream(),
            "sessions": {k: s.get(ACC[k][0], 0) for k in accounts if s.get(ACC[k][0], 0)},
            "account_count": {k: acct_count(k) for k in accounts}}
    snap["account_count"] = {k: v for k, v in snap["account_count"].items() if v}
    print("   snapshot", label, json.dumps({k: snap[k] for k in ("upstream", "sessions", "account_count")}))
    return snap

def wait_idle(limit=90):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if not upstream() and not pj("/clients")["clients"]:
                return round(time.time() - t0, 1)
        except Exception:
            pass
        time.sleep(1)
    return None

def record(tid, area, title, ok, observed, expected="", note="", status=None):
    st = status or ("PASS" if ok else "FAIL")
    RESULTS[:] = [r for r in RESULTS if r["id"] != tid]
    RESULTS.append(dict(id=tid, area=area, title=title, status=st, expected=expected, observed=observed, note=note))
    print(f"[{st}] {tid} {title}\n       observed: {json.dumps(observed) if not isinstance(observed, str) else observed}")
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(RESULTS, f, indent=1)

# ------------------------------------------------------------------ catalogue ids (editor ids)
CAT = {}
def load_catalogue():
    _, b = user_api("L", "get_live_streams"); live = json.loads(b)
    _, b = user_api("L", "get_vod_streams"); vod = json.loads(b)
    _, b = user_api("L", "get_series"); ser = json.loads(b)
    CAT["live"] = {s["name"]: s["stream_id"] for s in live}
    CAT["vod"] = {s["name"]: (s["stream_id"], s["container_extension"]) for s in vod}
    CAT["ep"] = {}
    for s in ser:
        _, b = user_api("L", "get_series_info", series_id=s["series_id"]); info = json.loads(b)
        for season, eps in info["episodes"].items():
            for e in eps:
                CAT["ep"][f"{s['name']} S{int(season)}E{e['episode_num']}"] = (e["id"], e["container_extension"])
    print("catalogue:", json.dumps(CAT))

PROV = {"POC Movie A": 1001, "POC Movie B": 1002, "POC Movie C": 1003, "POC Movie D": 1004,
        "POC Series A S1E1": 3101, "POC Series A S1E2": 3102, "POC Series B S1E1": 3201,
        "POC Series B S1E2": 3202, "POC Series B S1E3": 3203, "POC Series B S2E1": 3211}

def url(k, kind, name, pw=None, ext=None):
    u, p = ACC[k]; p = pw or p
    if kind == "live":
        return f"{E}/live/{u}/{p}/{CAT['live'][name]}.{ext or 'ts'}"
    if kind == "movie":
        sid, e = CAT["vod"][name]; return f"{E}/movie/{u}/{p}/{sid}.{ext or e}"
    sid, e = CAT["ep"][name]; return f"{E}/series/{u}/{p}/{sid}.{ext or e}"

# ------------------------------------------------------------------ simulated player
class Viewer(threading.Thread):
    def __init__(self, label, link, rate=RATE, range_start=None, ua=None):
        super().__init__(daemon=True)
        self.label, self.link, self.rate, self.range_start = label, link, rate, range_start
        self.ua = ua or f"poc-player/{label}"
        self.status = None; self.final_url = None; self.headers = {}
        self.bytes = 0; self.head = bytearray(); self.tail = bytearray(); self.error = None
        self.timeline = []          # (t, total bytes)
        self.ended = False; self._halt = threading.Event(); self._pause = threading.Event()
        self.started = threading.Event(); self.resp = None

    def run(self):
        h = {"User-Agent": self.ua}
        if self.range_start is not None:
            h["Range"] = f"bytes={self.range_start}-"
        try:
            self.resp = U.urlopen(U.Request(self.link, headers=h), timeout=30)
            self.status = self.resp.status; self.final_url = self.resp.geturl(); self.headers = dict(self.resp.headers)
        except urllib.error.HTTPError as e:
            self.status = e.code; self.error = e.read()[:200].decode("utf-8", "replace"); self.started.set(); return
        except Exception as e:
            self.status = -1; self.error = repr(e); self.started.set(); return
        self.started.set()
        t0 = time.time(); budget = 0.0
        try:
            while not self._halt.is_set():
                if self._pause.is_set():
                    time.sleep(0.2); t0 = time.time(); budget = self.bytes; continue
                chunk = self.resp.read(32768)
                if not chunk:
                    self.ended = True; break
                self.bytes += len(chunk)
                if len(self.head) < 3_000_000:
                    self.head += chunk[:3_000_000 - len(self.head)]
                self.tail += chunk; del self.tail[:-2_000_000]
                self.timeline.append((time.time(), self.bytes))
                ahead = (self.bytes - budget) / self.rate - (time.time() - t0)
                if ahead > 0:
                    time.sleep(ahead)
        except Exception as e:
            self.error = repr(e)
        finally:
            try: self.resp.close()
            except Exception: pass

    def start_wait(self, t=30):
        self.start(); self.started.wait(t); return self

    def bytes_since(self, t):
        before = [b for (tt, b) in self.timeline if tt <= t]
        return self.bytes - (before[-1] if before else 0)

    def pause(self): self._pause.set()
    def resume(self): self._pause.clear()

    def stop(self):
        self._halt.set(); self.join(10)

    def abort(self):
        """Unexpected disconnect: TCP RST (SO_LINGER 0) without a clean close."""
        try:
            sock = self.resp.fp.raw._sock
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            sock.close()
        except Exception as e:
            self.error = f"abort: {e!r}"
        self._halt.set(); self.join(10)

    def playing(self, window=5, min_bytes=60_000):
        return self.is_alive() and self.bytes_since(time.time() - window) >= min_bytes

# ------------------------------------------------------------------ media validation
def ffjson(args):
    r = subprocess.run(["ffprobe", "-v", "error", "-of", "json"] + args, capture_output=True, text=True, timeout=60)
    try: return json.loads(r.stdout or "{}")
    except Exception: return {}

def validate(v, kind):
    """Decode what the viewer actually received. Returns dict with codecs, decode errors, etc."""
    res = {"bytes": v.bytes, "status": v.status}
    if not v.head:
        res["valid"] = False; return res
    base = f"{OUT}/samples/{v.label}"
    open(base + ".head", "wb").write(v.head)
    open(base + ".tail", "wb").write(v.tail)
    pr = ffjson(["-show_streams", "-show_format", base + ".head"])
    res["codecs"] = sorted({s.get("codec_name") for s in pr.get("streams", [])})
    res["format"] = pr.get("format", {}).get("format_name")
    # Decode a sample: count video frames and decoder errors (TS live: tail sample too)
    def decode(f):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-map", "0:v:0?", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=120)
        frames = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                                 "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", f],
                                capture_output=True, text=True, timeout=120).stdout.strip()
        # errors caused only by our sample being cut at 3 MB / 2 MB are not playback errors
        trunc = ("partial file", "Input buffer exhausted", "Error submitting packet", "Invalid NAL unit size",
                 "missing picture in access unit", "error while decoding MB", "corrupted macroblock", "concealing",
                 "Error splitting the input", "Decoding error", "File ended prematurely",
                 "non-existing PPS", "decode_slice_header error", "no frame!", "Invalid level prefix", "cbp too large",
                 "Last message repeated", "mmco", "top block unavailable", "left block unavailable")
        errs = [l for l in r.stderr.splitlines() if l.strip()]
        real = [l for l in errs if not any(t in l for t in trunc)]
        return {"all": len(errs), "non_truncation": len(real)}, frames
    res["head_decode_errors"], res["head_frames"] = decode(base + ".head")
    if kind in ("live", "ts") and len(v.tail) > 300_000:
        res["tail_decode_errors"], res["tail_frames"] = decode(base + ".tail")
        # PTS progression proves continuous live data, not a repeated buffer
        p1 = ffjson(["-select_streams", "v:0", "-show_entries", "packet=pts_time", "-read_intervals", "%+#1", base + ".head"])
        p2 = ffjson(["-select_streams", "v:0", "-show_entries", "packet=pts_time", "-read_intervals", "%+#1", base + ".tail"])
        try:
            res["pts_advance_s"] = round(float(p2["packets"][0]["pts_time"]) - float(p1["packets"][0]["pts_time"]), 1)
        except Exception:
            res["pts_advance_s"] = None
    import re as _re
    m = _re.search(r"\d+", str(res["head_frames"])); fr = int(m.group()) if m else 0
    res["head_frames"] = fr
    res["valid"] = bool(res["codecs"]) and "h264" in res["codecs"] and fr > 10 and res["head_decode_errors"]["non_truncation"] == 0
    return res

def verify_vod(v, prov_id, kind="movie", offset=0):
    """sha256 of EVERYTHING received (up to 3 MB) vs the provider's file at the same offset/length."""
    n = len(v.head)
    want = json.load(U.urlopen(f"{OR}/verify?kind={kind}&id={prov_id}&start={offset}&len={n}", timeout=10))
    got = hashlib.sha256(bytes(v.head)).hexdigest()
    return (n > 0 and got == want["sha256"]), want["size"]

def stop_all(*vs):
    for v in vs:
        if v.is_alive(): v.stop()

def leak_scan(text):
    return [s for s in PROVIDER_SECRETS if s in text]

# ================================================================== TESTS
def t_login():
    phase("2. login / expiry / isolation")
    for k, exp in (("A", 200), ("B", 200), ("C", 200), ("E", 200), ("D", 401)):
        st, b = user_api(k)
        ui = json.loads(b).get("user_info", {}) if st == 200 else {}
        record(f"2.1-{k}", "accounts", f"Xtream login viewer {k}" + (" (expired)" if k == "D" else ""),
               st == exp, {"http": st, "auth": ui.get("auth"), "max_connections": ui.get("max_connections"),
                           "exp_date": ui.get("exp_date")}, f"HTTP {exp}")
    st, _ = user_api("A", pw="wrong-password")
    record("2.2", "accounts", "Wrong password rejected", st in (401, 403), {"http": st}, "401/403")
    st, _ = user_api("A", pw=ACC["B"][1])
    record("2.3", "accounts", "A's username with B's password rejected", st in (401, 403), {"http": st}, "401/403")
    # isolation of data: each account sees its own username / limit
    st, b = user_api("C"); ui = json.loads(b)["user_info"]
    record("2.4", "accounts", "Account data isolation (C sees its own username and limit)",
           ui["username"] == ACC["C"][0] and ui["max_connections"] == "2", {"username_matches": ui["username"] == ACC["C"][0], "max": ui["max_connections"]})

def t_simultaneous():
    phase("3. simultaneous playback A live / B movie / C episode / E other movie")
    o0 = opened()
    vs = {"A": Viewer("S3_A_live_ch1", url("A", "live", "POC Channel 1")),
          "B": Viewer("S3_B_movieA_mp4", url("B", "movie", "POC Movie A")),
          "C": Viewer("S3_C_SB_S1E3", url("C", "episode", "POC Series B S1E3")),
          "E": Viewer("S3_E_movieB_mkv", url("E", "movie", "POC Movie B"))}
    for v in vs.values(): v.start_wait()
    time.sleep(45)
    snap = snapshot("simultaneous")
    playing = {k: v.playing() for k, v in vs.items()}
    rates = {k: round(v.bytes_since(time.time() - 30) / 30 / 1000, 1) for k, v in vs.items()}
    stop_all(*vs.values())
    val = {k: validate(v, "live" if k == "A" else "vod") for k, v in vs.items()}
    sha = {"B": verify_vod(vs["B"], 1001)[0], "E": verify_vod(vs["E"], 1002)[0],
           "C": verify_vod(vs["C"], 3203, "episode")[0]}
    ok = all(playing.values()) and all(x["valid"] for x in val.values()) and all(sha.values())
    record("3.1", "simultaneous", "A live + B movie + C episode + E other movie at the same time", ok,
           {"playing_after_45s": playing, "kB_per_s_last30s": rates, "decoded": {k: {x: val[k].get(x) for x in ("codecs", "head_frames", "head_decode_errors", "pts_advance_s")} for k in val},
            "bytes_match_provider_file": sha, "upstream": snap["upstream"], "sessions": snap["sessions"],
            "account_count": snap["account_count"], "upstream_opened": opened_delta(o0)})
    wait_idle()

def pair(tid, title, a, b, expect_upstream, expect_note, stagger=3):
    o0 = opened()
    va = a.start_wait(); time.sleep(stagger); vb = b.start_wait(); time.sleep(20)
    snap = snapshot(tid)
    st = {a.label: (a.status, a.playing()), b.label: (b.status, b.playing())}
    stop_all(a, b)
    obs = {"http/playing": st, "upstream_active": snap["upstream"], "upstream_opened": opened_delta(o0),
           "viewer_sessions": snap["sessions"], "account_count": snap["account_count"]}
    return obs, snap

def t_accounting():
    phase("4. connection accounting")
    # 4.1 same live channel, two accounts
    obs, s = pair("4.1", "", Viewer("4.1_A_ch1", url("A", "live", "POC Channel 1")), Viewer("4.1_B_ch1", url("B", "live", "POC Channel 1")), 1, "")
    shared = s["upstream"].get("live:ch1") == 1
    charged = s["account_count"].get("A", 0) == 1 and s["account_count"].get("B", 0) == 1
    both = all(x[1] for x in obs["http/playing"].values())
    record("4.1", "accounting", "Two viewers (A, B) on the same live channel", both and shared, obs,
           "1 upstream, 2 sessions, A=1 and B=1", note=("B is not charged: account_count only counts the account that opened the shared stream" if not charged else "both charged"))
    record("4.1b", "accounting", "Account count when joining a shared live stream (B charged?)", charged,
           {"account_count": s["account_count"]}, "A=1, B=1")
    wait_idle()
    # 4.2 different live channels
    obs, s = pair("4.2", "", Viewer("4.2_A_ch1", url("A", "live", "POC Channel 1")), Viewer("4.2_B_ch2", url("B", "live", "POC Channel 2")), 2, "")
    record("4.2", "accounting", "Two viewers on different live channels",
           all(x[1] for x in obs["http/playing"].values()) and s["upstream"].get("live:ch1") == 1 and s["upstream"].get("live:ch2") == 1
           and s["account_count"].get("A") == 1 and s["account_count"].get("B") == 1, obs, "2 upstream, A=1, B=1")
    wait_idle()
    # 4.3 same movie, two accounts
    obs, s = pair("4.3", "", Viewer("4.3_B_movieA", url("B", "movie", "POC Movie A")), Viewer("4.3_E_movieA", url("E", "movie", "POC Movie A")), 2, "")
    record("4.3", "accounting", "Two viewers (B, E) on the same movie",
           all(x[1] for x in obs["http/playing"].values()) and s["account_count"].get("B") == 1 and s["account_count"].get("E") == 1,
           obs, "2 upstream (VOD is per client), B=1, E=1",
           note="VOD is not shared by design: each viewer needs its own upstream connection")
    wait_idle()
    # 4.4 different movies
    obs, s = pair("4.4", "", Viewer("4.4_B_movieA", url("B", "movie", "POC Movie A")), Viewer("4.4_E_movieB", url("E", "movie", "POC Movie B")), 2, "")
    record("4.4", "accounting", "Two viewers on different movies",
           all(x[1] for x in obs["http/playing"].values()) and s["account_count"].get("B") == 1 and s["account_count"].get("E") == 1, obs, "2 upstream, B=1, E=1")
    wait_idle()
    # 4.5 channel switching (player closes ch1, opens ch2 immediately) for a max=1 account
    a1 = Viewer("4.5_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(10)
    t_sw = time.time(); a1.stop()
    a2 = Viewer("4.5_A_ch2", url("A", "live", "POC Channel 2")).start_wait()
    first_ok = a2.status == 200
    retries = 0
    while a2.status != 200 and retries < 15:        # what a real player does: retry
        time.sleep(1); retries += 1
        a2 = Viewer(f"4.5_A_ch2_retry{retries}", url("A", "live", "POC Channel 2")).start_wait()
    time.sleep(10); s = snapshot("4.5")
    record("4.5", "accounting", "Viewer A (max 1) switches channel ch1 -> ch2",
           a2.playing() and "live:ch1" not in s["upstream"] and s["account_count"].get("A") == 1,
           {"first_attempt_http": None if first_ok else "refused", "retries_needed": retries,
            "switch_time_s": round(a2.timeline[0][0] - t_sw, 2) if a2.timeline else None,
            "upstream": s["upstream"], "account_count": s["account_count"], "sessions": s["sessions"]},
           "ch2 plays at once, ch1 upstream closed, A=1")
    a2.stop(); wait_idle()
    # 4.5b zapping without closing first (overlap) -> must not leak a slot
    a1 = Viewer("4.5b_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(5)
    a2 = Viewer("4.5b_A_ch2", url("A", "live", "POC Channel 2")).start_wait()
    record("4.5b", "accounting", "Max-1 account opens a 2nd channel before closing the 1st", a2.status != 200 and a1.playing(),
           {"second_http": a2.status, "first_still_playing": a1.playing()}, "second refused, first unaffected")
    stop_all(a1, a2); wait_idle()
    # 4.6 stop playback
    a = Viewer("4.6_A_ch3", url("A", "live", "POC Channel 3")).start_wait(); time.sleep(8)
    t0 = time.time(); a.stop()
    cleaned = None
    for _ in range(60):
        if not upstream("live:ch3") and acct_count("A") == 0 and not sessions().get(ACC["A"][0]):
            cleaned = round(time.time() - t0, 1); break
        time.sleep(0.5)
    record("4.6", "accounting", "Viewer stops playback: upstream, session and count released", cleaned is not None and cleaned < 15,
           {"released_after_s": cleaned}, "< 15 s")
    wait_idle()
    # 4.7 unexpected disconnect (TCP RST), live and VOD
    for kind, link, key in (("live", url("A", "live", "POC Channel 1"), "live:ch1"),
                            ("vod", url("B", "movie", "POC Movie B"), "movie:1002")):
        acc = "A" if kind == "live" else "B"
        v = Viewer(f"4.7_{acc}_{kind}", link).start_wait(); time.sleep(8)
        t0 = time.time(); v.abort(); released = None; again = None
        for _ in range(240):
            if not upstream(key) and acct_count(acc) == 0:
                released = round(time.time() - t0, 1); break
            time.sleep(0.5)
        v2 = Viewer(f"4.7_{acc}_{kind}_reconnect", link).start_wait(); time.sleep(4)
        again = (v2.status, v2.playing()); v2.stop()
        record(f"4.7-{kind}", "accounting", f"Unexpected disconnect (TCP reset) during {kind} playback",
               released is not None and released < 60 and again[1],
               {"released_after_s": released, "reconnect_http_playing": again}, "released < 60 s; same account can reconnect")
        wait_idle()
    # 4.8 expired account
    o0 = opened()
    d = Viewer("4.8_D_live", url("D", "live", "POC Channel 1")).start_wait(); time.sleep(3)
    dm = Viewer("4.8_D_movie", url("D", "movie", "POC Movie A")).start_wait(); time.sleep(3)
    de = Viewer("4.8_D_episode", url("D", "episode", "POC Series A S1E1")).start_wait(); time.sleep(3)
    od = opened_delta(o0)
    record("4.8", "accounting", "Expired account (D) attempts live, movie and episode playback",
           all(x.status in (401, 403) for x in (d, dm, de)) and not od,
           {"http": [d.status, dm.status, de.status], "bytes": [d.bytes, dm.bytes, de.bytes], "upstream_opened": od}, "401/403, no upstream")
    stop_all(d, dm, de); wait_idle()
    # 4.9 exceeding max_connections: live, VOD, mixed, and C (max 2)
    def exceed(tid, title, acc, links, allowed):
        o0 = opened(); vs = []
        for i, l in enumerate(links):
            vs.append(Viewer(f"{tid}_{acc}_{i}", l).start_wait()); time.sleep(4)
        time.sleep(8); s = snapshot(tid)
        sts = [v.status for v in vs]; pl = [v.playing() for v in vs]
        ok = sum(1 for x in sts if x == 200) == allowed and all(pl[:allowed])
        record(tid, "limits", title, ok, {"http": sts, "playing": pl, "upstream": s["upstream"],
               "account_count": s["account_count"], "sessions": s["sessions"], "upstream_opened": opened_delta(o0)},
               f"{allowed} allowed, the rest refused, allowed ones unaffected")
        stop_all(*vs); wait_idle()
    exceed("4.9a", "A (max 1): live ch1 then live ch2", "A", [url("A", "live", "POC Channel 1"), url("A", "live", "POC Channel 2")], 1)
    exceed("4.9b", "B (max 1): movie A then movie B", "B", [url("B", "movie", "POC Movie A"), url("B", "movie", "POC Movie B")], 1)
    exceed("4.9c", "B (max 1): movie A twice (same title)", "B", [url("B", "movie", "POC Movie A"), url("B", "movie", "POC Movie A")], 1)
    exceed("4.9d", "B (max 1): episode then movie", "B", [url("B", "episode", "POC Series A S1E1"), url("B", "movie", "POC Movie A")], 1)
    exceed("4.9e", "C (max 2): ch1, ch2, ch3", "C", [url("C", "live", n) for n in ("POC Channel 1", "POC Channel 2", "POC Channel 3")], 2)
    exceed("4.9f", "A (max 1): same live channel twice", "A", [url("A", "live", "POC Channel 1"), url("A", "live", "POC Channel 1")], 1)
    # 4.9g shared-stream bypass: L holds ch1, then B joins ch1 (pooled, not charged), then B opens ch2
    l = Viewer("4.9g_L_ch1", url("L", "live", "POC Channel 1")).start_wait(); time.sleep(4)
    b1 = Viewer("4.9g_B_ch1", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(4)
    b2 = Viewer("4.9g_B_ch2", url("B", "live", "POC Channel 2")).start_wait(); time.sleep(4)
    b3 = Viewer("4.9g_B_ch1_again", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(8)
    s = snapshot("4.9g")
    n_b = sum(1 for v in (b1, b2, b3) if v.status == 200 and v.playing())
    record("4.9g", "limits", "B (max 1) joins a channel another account already watches, then opens more",
           n_b <= 1, {"B_streams_playing": n_b, "http": [b1.status, b2.status, b3.status], "account_count": s["account_count"],
                      "sessions": s["sessions"], "upstream": s["upstream"]}, "B limited to 1 stream")
    stop_all(l, b1, b2, b3); wait_idle()

def t_formats():
    phase("5. playback formats")
    cases = [("5.1", "MPEG-TS live", "A", "live", "POC Channel 2", None, "live"),
             ("5.3", "MP4 VOD", "B", "movie", "POC Movie A", 1001, "movie"),
             ("5.4", "MKV VOD", "B", "movie", "POC Movie B", 1002, "movie"),
             ("5.5", "MPEG-TS VOD", "B", "movie", "POC Movie C", 1003, "movie"),
             ("5.6e", "MP4 episode", "B", "episode", "POC Series B S2E1", 3211, "episode")]
    for tid, title, acc, kind, name, pid, vk in cases:
        v = Viewer(f"{tid}_{name.replace(' ', '_')}", url(acc, kind, name)).start_wait(); time.sleep(20)
        playing = v.playing(); v.stop(); val = validate(v, "live" if kind == "live" else "vod")
        same = verify_vod(v, pid, vk)[0] if pid else None
        ok = playing and val["valid"] and (same in (None, True))
        record(tid, "formats", title, ok, {"http": v.status, "content_type": v.headers.get("Content-Type"), "playing": playing,
               **{k: val.get(k) for k in ("codecs", "format", "head_frames", "head_decode_errors", "tail_decode_errors", "pts_advance_s")},
               "bytes_match_provider_file": same})
        wait_idle(30)
    # 5.6 HLS VOD (movie D, container m3u8)
    v = Viewer("5.6_movieD_hls", url("B", "movie", "POC Movie D")).start_wait(); time.sleep(10)
    body = bytes(v.head[:400]).decode("utf-8", "replace"); v.stop()
    seg_ok = None; detail = {"http": v.status, "content_type": v.headers.get("Content-Type"), "bytes": v.bytes, "first_bytes": body[:160]}
    if v.status == 200 and body.startswith("#EXTM3U"):
        segs = [l for l in body.splitlines() if l and not l.startswith("#")]
        if segs:
            seg = urllib.parse.urljoin(v.final_url, segs[0])
            try:
                d = U.urlopen(seg, timeout=20).read(); open(f"{OUT}/samples/5.6_seg.ts", "wb").write(d)
                seg_ok = "h264" in json.dumps(ffjson(["-show_streams", f"{OUT}/samples/5.6_seg.ts"]))
                detail["segment_url_shape"] = urllib.parse.urlparse(seg).path[:60]
            except Exception as e:
                detail["segment_error"] = repr(e)[:200]
    detail["segment_decodes"] = seg_ok
    record("5.6", "formats", "HLS VOD (movie with container m3u8)", bool(seg_ok), detail, "playlist + decodable segments")
    wait_idle(30)
    # 5.7 Seeking / HTTP Range
    size = json.load(U.urlopen(f"{OR}/verify?kind=movie&id=1002&start=0"))["size"]
    for frac in (0.5, 0.9):
        off = int(size * frac)
        v = Viewer(f"5.7_range_{int(frac*100)}", url("B", "movie", "POC Movie B"), range_start=off).start_wait(); time.sleep(5); v.stop()
        same, _ = verify_vod(v, 1002, "movie", off)
        record(f"5.7-{int(frac*100)}", "formats", f"Seek via HTTP Range to {int(frac*100)}% of MKV",
               v.status == 206 and same, {"http": v.status, "content_range": v.headers.get("Content-Range"), "bytes_match_provider_at_offset": same})
        wait_idle(30)
    v = Viewer("5.7_range_416", url("B", "movie", "POC Movie B"), range_start=size + 1000).start_wait(); v.stop()
    record("5.7-416", "formats", "Range beyond end of file", v.status == 416, {"http": v.status}, "416")
    wait_idle(30)
    # 5.8 pause / resume (60 s, socket kept open), VOD and live
    for tid, acc, kind, name in (("5.8-vod", "B", "movie", "POC Movie A"), ("5.8-live", "A", "live", "POC Channel 1")):
        v = Viewer(f"{tid}", url(acc, kind, name)).start_wait(); time.sleep(10)
        b_before = v.bytes; v.pause(); time.sleep(60); s_pause = snapshot(tid + "-paused")
        v.resume(); time.sleep(15)
        resumed = v.bytes_since(time.time() - 10)
        record(tid, "formats", f"Pause 60 s then resume ({kind})", resumed > 200_000 and not v.ended,
               {"bytes_before_pause": b_before, "bytes_10s_after_resume": resumed, "ended": v.ended, "error": v.error,
                "upstream_while_paused": s_pause["upstream"], "account_count_while_paused": s_pause["account_count"]})
        v.stop(); wait_idle(60)
    # 5.9 long idle (5 min paused) then resume, then player-style reconnect with Range
    v = Viewer("5.9_long_idle_vod", url("B", "movie", "POC Movie B")).start_wait(); time.sleep(10)
    pos = v.bytes; v.pause(); time.sleep(300); s_idle = snapshot("5.9-idle")
    v.resume(); time.sleep(15); resumed = v.bytes_since(time.time() - 10); v.stop()
    r = Viewer("5.9_reconnect_range", url("B", "movie", "POC Movie B"), range_start=pos).start_wait(); time.sleep(5); r.stop()
    same, _ = verify_vod(r, 1002, "movie", pos)
    record("5.9", "formats", "Idle 5 min on a paused movie, then resume (same socket) or reconnect with Range",
           r.status == 206 and same, {"same_socket_bytes_after_resume": resumed, "same_socket_ended": v.ended, "same_socket_error": v.error,
                                      "upstream_while_idle": s_idle["upstream"], "account_count_while_idle": s_idle["account_count"],
                                      "reconnect_http": r.status, "reconnect_bytes_match": same},
           "reconnect with Range works; note what the paused socket did")
    wait_idle(60)
    v = Viewer("5.9_long_idle_live", url("A", "live", "POC Channel 3")).start_wait(); time.sleep(10)
    v.pause(); time.sleep(300); s_idle = snapshot("5.9-live-idle"); v.resume(); time.sleep(15)
    resumed = v.bytes_since(time.time() - 10); v.stop()
    a2 = Viewer("5.9_live_after_idle", url("A", "live", "POC Channel 3")).start_wait(); time.sleep(5); a2.stop()
    record("5.9-live", "formats", "Idle 5 min on paused live, then resume / reopen", a2.status == 200 and a2.bytes > 100_000,
           {"same_socket_bytes_after_resume": resumed, "same_socket_error": v.error, "upstream_while_idle": s_idle["upstream"],
            "account_count_while_idle": s_idle["account_count"], "reopen_http": a2.status},
           "reopen works; note what the paused socket did")
    wait_idle(60)

def t_hls_live():
    phase("5.2 HLS live (playlist output = m3u8)")
    v = Viewer("5.2_hls_live", url("A", "live", "POC Channel 1", ext="m3u8")).start_wait(); time.sleep(3)
    body = bytes(v.head[:2000]).decode("utf-8", "replace"); final = v.final_url; v.stop()
    detail = {"http": v.status, "content_type": v.headers.get("Content-Type"), "is_playlist": body.startswith("#EXTM3U")}
    ok = False
    if detail["is_playlist"]:
        # play it like a player: poll playlist, fetch new segments for 30 s with a 2nd viewer in parallel
        def hls_player(label, acc, out):
            u = url(acc, "live", "POC Channel 1", ext="m3u8"); seen = set(); got = []; t0 = time.time(); errors = 0
            pl_url = U.urlopen(u, timeout=20).geturl()
            while time.time() - t0 < 30:
                try:
                    pl = U.urlopen(pl_url, timeout=10).read().decode()
                    if pl_url.endswith(".m3u8") is False and "#EXT-X-STREAM-INF" in pl:
                        pl_url = urllib.parse.urljoin(pl_url, [l for l in pl.splitlines() if l and not l.startswith("#")][0]); continue
                    for l in pl.splitlines():
                        if l and not l.startswith("#") and l not in seen:
                            seen.add(l); got.append(U.urlopen(urllib.parse.urljoin(pl_url, l), timeout=10).read())
                except Exception:
                    errors += 1
                time.sleep(1)
            data = b"".join(got); open(f"{OUT}/samples/{label}.ts", "wb").write(data)
            out[label] = {"segments": len(got), "bytes": len(data), "errors": errors,
                          "codecs": sorted({s.get("codec_name") for s in ffjson(["-show_streams", f"{OUT}/samples/{label}.ts"]).get("streams", [])})}
        out = {}; o0 = opened()
        th = [threading.Thread(target=hls_player, args=(f"5.2_{a}", a, out)) for a in ("A", "C")]
        for t in th: t.start()
        time.sleep(15); s = snapshot("5.2")
        for t in th: t.join()
        detail.update(players=out, upstream_opened=opened_delta(o0), account_count=s["account_count"], sessions=s["sessions"])
        ok = all(x["segments"] >= 8 and "h264" in x["codecs"] for x in out.values())
        h = opened_delta(o0)
        detail["one_origin_encoder_for_both"] = h.get("live:ch1:hls", 0) <= 1
        detail["origin_segment_requests_vs_player_segments"] = (h.get("live:ch1:hls_seg_requests", 0), sum(x["segments"] for x in out.values()))
    record("5.2", "formats", "HLS live (two viewers on the same HLS channel)", ok, detail)
    wait_idle(60)

def t_security():
    phase("6. security")
    # 6.1 playback requires valid viewer auth
    res = {}
    for lab, link in (("no-such-user", f"{E}/live/nobody/nothing/{CAT['live']['POC Channel 1']}.ts"),
                      ("wrong-password", url("A", "live", "POC Channel 1", pw="wrong")),
                      ("provider-creds", f"{E}/live/poc/synthetic-test-only/{CAT['live']['POC Channel 1']}.ts"),
                      ("movie-wrong-password", url("A", "movie", "POC Movie A", pw="wrong"))):
        v = Viewer(f"6.1_{lab}", link).start_wait(); time.sleep(2); v.stop(); res[lab] = (v.status, v.bytes)
    record("6.1", "security", "Playback URLs require valid viewer credentials", all(s in (401, 403, 404) and b == 0 for s, b in res.values()), res)
    wait_idle(30)
    # 6.2 session URL replay: a 3rd party uses A's proxy session URL (no credentials)
    a = Viewer("6.2_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(5)
    sess = a.final_url
    x = Viewer("6.2_intruder", sess, ua="intruder").start_wait(); time.sleep(8)
    s = snapshot("6.2")
    intr = (x.status, x.playing())
    record("6.2", "security", "Another client reuses A's proxy session URL without credentials", not intr[1],
           {"session_url_shape": urllib.parse.urlparse(sess).path.rsplit('/', 1)[0] + "/<stream_id>?" + urllib.parse.urlparse(sess).query.split('=')[0] + "=<username>",
            "intruder_http": intr[0], "intruder_playing": intr[1], "sessions": s["sessions"], "account_count": s["account_count"]},
           "refused")
    stop_all(a, x); wait_idle()
    # 6.2b replay after the owner stopped
    y = Viewer("6.2b_intruder_after", sess, ua="intruder").start_wait(); time.sleep(5); y.stop()
    record("6.2b", "security", "Replay of A's session URL after A stopped", not (y.status == 200 and y.bytes > 100_000),
           {"http": y.status, "bytes": y.bytes})
    wait_idle()
    # 6.2c VOD session URL replay
    b = Viewer("6.2c_B_movie", url("B", "movie", "POC Movie A")).start_wait(); time.sleep(4)
    z = Viewer("6.2c_intruder", b.final_url, ua="intruder").start_wait(); time.sleep(5)
    s = snapshot("6.2c"); zr = (z.status, z.playing()); stop_all(b, z)
    record("6.2c", "security", "Another client reuses B's VOD session URL", not zr[1],
           {"intruder_http": zr[0], "intruder_playing": zr[1], "account_count": s["account_count"], "sessions": s["sessions"]})
    wait_idle()
    # 6.3 expiry during playback: E expires while watching
    e = Viewer("6.3_E_live", url("E", "live", "POC Channel 2")).start_wait(); time.sleep(5)
    open(f"{OUT}/expire_E.flag", "w").write("1")   # host-side controller sets E.expires_at = now
    for _ in range(60):
        if not os.path.exists(f"{OUT}/expire_E.flag"): break
        time.sleep(1)
    time.sleep(30)
    still = e.playing(); st, _ = user_api("E")
    e2 = Viewer("6.3_E_new", url("E", "live", "POC Channel 3")).start_wait(); time.sleep(3)
    record("6.3", "security", "Account expires during playback: new streams refused", e2.status in (401, 403) and st in (401, 403),
           {"login_after_expiry_http": st, "new_stream_http": e2.status, "running_stream_still_playing_30s_after_expiry": still},
           "new stream refused", note="running stream is not cut at expiry" if still else "running stream was cut")
    stop_all(e, e2); wait_idle()
    # 6.4 provider credentials / host never visible to viewers
    leaks = {}
    for action in (None, "get_live_categories", "get_live_streams", "get_vod_categories", "get_vod_streams",
                   "get_series_categories", "get_series", "get_short_epg"):
        kw = {"stream_id": CAT["live"]["POC Channel 1"]} if action == "get_short_epg" else {}
        st, b = user_api("A", action, **kw); f = leak_scan(b.decode("utf-8", "replace"))
        if f: leaks[action or "user_info"] = f
    for sid in (1, 2):
        st, b = user_api("A", "get_series_info", series_id=sid); f = leak_scan(b.decode("utf-8", "replace"))
        if f: leaks[f"get_series_info:{sid}"] = f
    st, b = user_api("A", "get_vod_info", vod_id=CAT["vod"]["POC Movie A"][0]); f = leak_scan(b.decode("utf-8", "replace"))
    if f: leaks["get_vod_info"] = f
    u, p = ACC["A"]
    for path in (f"get.php?username={u}&password={p}&type=m3u_plus&output=ts", f"xmltv.php?username={u}&password={p}"):
        try:
            t = U.urlopen(f"{E}/{path}", timeout=30).read().decode("utf-8", "replace")
            f = leak_scan(t)
            if f: leaks[path.split("?")[0]] = f
        except Exception as ex:
            leaks[path.split("?")[0]] = f"error {ex}"
    for kind, name in (("live", "POC Channel 1"), ("movie", "POC Movie A"), ("episode", "POC Series A S1E1"), ("movie", "POC Movie D")):
        v = Viewer(f"6.4_{kind}", url("A" if kind == "live" else "B", kind, name)).start_wait(); time.sleep(2)
        hdr = json.dumps(v.headers) + (v.final_url or "")
        if name == "POC Movie D": hdr += bytes(v.head[:4000]).decode("utf-8", "replace")
        v.stop(); f = leak_scan(hdr)
        if f: leaks[f"playback:{kind}:{name}"] = f
        wait_idle(30)
    record("6.4", "security", "Provider credentials/host absent from all viewer-facing responses and URLs", not leaks, leaks or "none found")
    # 6.4b user_info active_cons: is it the viewer's own count?
    l1 = Viewer("6.4b_L_ch1", url("L", "live", "POC Channel 1")).start_wait()
    l2 = Viewer("6.4b_L_ch2", url("L", "live", "POC Channel 2")).start_wait(); time.sleep(5)
    st, b = user_api("A"); ac = json.loads(b)["user_info"]["active_cons"]
    record("6.4b", "security", "Viewer A's user_info.active_cons reflects only A's own streams (A is idle)", ac == "0",
           {"A_active_cons_while_only_L_watches_2_streams": ac})
    stop_all(l1, l2); wait_idle()
    # 6.5 management API through the editor's public route
    res = {}
    for path in ("/m3u-proxy/stats", "/m3u-proxy/clients", "/m3u-proxy/streams/by-metadata?field=playlist_auth_id&value=1", "/m3u-proxy/health"):
        try: r = U.urlopen(E + path, timeout=10); res[path] = r.status
        except urllib.error.HTTPError as ex: res[path] = ex.code
        except Exception as ex: res[path] = repr(ex)[:60]
    record("6.5", "security", "Proxy management API not usable without the token via the editor's public route",
           all(v in (401, 403, 404) for k, v in res.items() if "health" not in k), res)

def t_load(n=20, seconds=60):
    phase(f"load {n} viewers")
    names = list(CAT["live"]) + list(CAT["vod"])[:3]
    vs = []
    for i in range(n):
        name = names[i % len(names)]
        kind = "live" if name in CAT["live"] else "movie"
        vs.append(Viewer(f"load_{i}", url("L", kind, name)).start_wait())
    time.sleep(seconds); s = snapshot("load")
    playing = sum(v.playing() for v in vs); stop_all(*vs)
    record(f"7.{n}", "load", f"{n} simultaneous viewers on one account (mix of 3 live channels + 3 movies)", playing == n,
           {"playing": playing, "upstream": s["upstream"], "sessions": s["sessions"]})
    wait_idle()

def main():
    for k in "ABCDEL":
        pass
    AUTH_ID.update(json.loads(os.environ["AUTH_IDS"]))
    load_catalogue()
    sel = sys.argv[1:] or ["login", "simultaneous", "accounting", "formats", "security", "load"]
    for name in sel:
        {"login": t_login, "simultaneous": t_simultaneous, "accounting": t_accounting, "formats": t_formats,
         "hls": t_hls_live, "security": t_security, "load": t_load,
         "load50": lambda: t_load(50, 60)}[name]()
    print("\nSUMMARY"); [print(f"  {r['status']:11s} {r['id']:8s} {r['title']}") for r in RESULTS]

if __name__ == "__main__":
    main()
