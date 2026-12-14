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
    """Viewer sessions charged to account k (the per-account playback-session set that
    max_connections is enforced against; patched build)."""
    return pj(f"/playback/owners/auth:{AUTH_ID[k]}")["active"]

def acct_sessions(k):
    return pj(f"/playback/owners/auth:{AUTH_ID[k]}")["sessions"]

def clear_holds(reason="test_reset"):
    """Between tests only: revoke sessions still held (e.g. the VOD tail hold) so the
    next test starts from zero. Logged so it is visible in the evidence."""
    cleared = {}
    for k in "ABCEL":
        for s in acct_sessions(k):
            U.urlopen(U.Request(f"{PX}/playback/sessions/{s['sid']}?reason={reason}", method="DELETE",
                                headers={"X-API-Token": TOKEN}), timeout=10).read()
            cleared[k] = cleared.get(k, 0) + 1
    if cleared:
        PHASELOG.write(f"{time.strftime('%H:%M:%S')}   clear_holds {cleared}\n"); PHASELOG.flush()
    return cleared

CTL_N = [0]
def ctl(action, *args, timeout=90):
    """Ask the host-side controller (lab/ctl.sh) to run a whitelisted action."""
    CTL_N[0] += 1; rid = f"{os.getpid()}_{CTL_N[0]}"; d = f"{OUT}/ctl"; os.makedirs(d, exist_ok=True)
    open(f"{d}/{rid}.tmp", "w").write(" ".join([action, *args]) + "\n"); os.rename(f"{d}/{rid}.tmp", f"{d}/{rid}.req")
    t0 = time.time()
    while time.time() - t0 < timeout:
        if os.path.exists(f"{d}/{rid}.done"):
            out = open(f"{d}/{rid}.done").read().strip(); os.remove(f"{d}/{rid}.done"); return out
        time.sleep(0.3)
    raise RuntimeError(f"controller did not answer {action}")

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
            if not upstream() and not pj("/clients")["clients"] and not any(acct_count(k) for k in "ABCEL"):
                return round(time.time() - t0, 1)
            if time.time() - t0 > 20 and not upstream() and not pj("/clients")["clients"]:
                clear_holds()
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
                d = U.urlopen(U.Request(seg, headers={"User-Agent": v.ua}), timeout=20).read(); open(f"{OUT}/samples/5.6_seg.ts", "wb").write(d)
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
        b_before = v.bytes; v.pause(); time.sleep(90); s_pause = snapshot(tid + "-paused")
        v.resume(); time.sleep(15)
        resumed = v.bytes_since(time.time() - 10)
        record(tid, "formats", f"Pause 90 s then resume ({kind})", resumed > 200_000 and not v.ended,
               {"bytes_before_pause": b_before, "bytes_10s_after_resume": resumed, "ended": v.ended, "error": v.error,
                "upstream_while_paused": s_pause["upstream"], "account_count_while_paused": s_pause["account_count"]})
        v.stop(); wait_idle(60)
    # 5.9 long idle (5 min paused) then resume, then player-style reconnect with Range
    v = Viewer("5.9_long_idle_vod", url("B", "movie", "POC Movie B")).start_wait(); time.sleep(10)
    pos = v.bytes; v.pause(); time.sleep(300); s_idle = snapshot("5.9-idle")
    v.resume(); time.sleep(15); resumed = v.bytes_since(time.time() - 10); v.stop()
    r = Viewer("5.9_reconnect_range", url("B", "movie", "POC Movie B"), range_start=pos, ua=v.ua).start_wait(); time.sleep(5); r.stop()  # same device reconnects
    same, _ = verify_vod(r, 1002, "movie", pos)
    record("5.9", "formats", "Idle 5 min on a paused movie, then resume (same socket) or reconnect with Range",
           r.status == 206 and same, {"same_socket_bytes_after_resume": resumed, "same_socket_ended": v.ended, "same_socket_error": v.error,
                                      "upstream_while_idle": s_idle["upstream"], "account_count_while_idle": s_idle["account_count"],
                                      "reconnect_http": r.status, "reconnect_bytes_match": same},
           "reconnect with Range works; note what the paused socket did")
    wait_idle(60)
    t_live_idle(300)

def t_live_idle(pause=300):
    tid = "5.9-live" if pause >= 300 else f"5.9-live-{pause}s"
    v = Viewer("5.9_long_idle_live", url("A", "live", "POC Channel 3")).start_wait(); time.sleep(10)
    v.pause(); time.sleep(pause); s_idle = snapshot(f"{tid}-idle"); v.resume(); time.sleep(15)
    resumed = v.bytes_since(time.time() - 10); v.stop()
    a2 = Viewer("5.9_live_after_idle", url("A", "live", "POC Channel 3"), ua=v.ua).start_wait()  # same device reopens
    time.sleep(5); a2_bytes = a2.bytes; a2.stop()
    record(tid, "formats", f"Idle {pause} s on paused live, then resume / reopen", a2.status == 200 and a2_bytes > 100_000,
           {"same_socket_bytes_after_resume": resumed, "same_socket_error": v.error, "upstream_while_idle": s_idle["upstream"],
            "account_count_while_idle": s_idle["account_count"], "reopen_http": a2.status, "reopen_bytes_5s": a2_bytes,
            "reopen_error": a2.error},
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
            # one device per account; A is the same device that ran the probe above
            ua = {"User-Agent": v.ua if acc == "A" else f"poc-hls/{label}"}
            get = lambda x, t: U.urlopen(U.Request(x, headers=ua), timeout=t)
            u = url(acc, "live", "POC Channel 1", ext="m3u8"); seen = set(); got = []; t0 = time.time(); errors = 0
            try:
                pl_url = get(u, 20).geturl()
            except Exception as e:
                out[label] = {"segments": 0, "bytes": 0, "errors": 1, "codecs": [], "open_error": repr(e)}; return
            while time.time() - t0 < 30:
                try:
                    pl = get(pl_url, 10).read().decode()
                    if pl_url.endswith(".m3u8") is False and "#EXT-X-STREAM-INF" in pl:
                        pl_url = urllib.parse.urljoin(pl_url, [l for l in pl.splitlines() if l and not l.startswith("#")][0]); continue
                    for l in pl.splitlines():
                        if l and not l.startswith("#") and l not in seen:
                            seen.add(l); got.append(get(urllib.parse.urljoin(pl_url, l), 10).read())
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
        ok = len(out) == 2 and all(8 <= x["segments"] <= 40 and "h264" in x["codecs"] for x in out.values())  # >40 in 30 s = segment links change on every refresh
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
           {"session_url_shape": urllib.parse.urlparse(sess).path.rsplit('/', 1)[0] + "/<stream_id>?" + urllib.parse.urlparse(sess).query.split('=')[0] + "=<token>",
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
    t_exp = time.time(); ctl("expire_e")   # editor's own model: E.expires_at = now - 1 s
    cut_after = None
    while time.time() - t_exp < 30:
        if not e.is_alive() or e.bytes_since(time.time() - 2) == 0:
            cut_after = round(time.time() - t_exp, 1); break
        time.sleep(0.25)
    still = e.playing(); st, _ = user_api("E")
    e2 = Viewer("6.3_E_new", url("E", "live", "POC Channel 3")).start_wait(); time.sleep(3)
    record("6.3", "security", "Account expires during playback: running stream cut, new streams refused",
           e2.status in (401, 403) and st in (401, 403) and not still and cut_after is not None and cut_after <= 10,
           {"login_after_expiry_http": st, "new_stream_http": e2.status, "running_stream_cut_after_s": cut_after,
            "running_stream_still_playing": still, "account_count_after": acct_count("E")},
           "running stream stops within 10 s of expiry; new stream refused")
    stop_all(e, e2); ctl("unexpire_e"); wait_idle()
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

# ================================================================== Priority 5 (patched build)
def q_set(link, **kw):
    pr = urllib.parse.urlparse(link); q = dict(urllib.parse.parse_qsl(pr.query))
    for k, v in kw.items():
        if v is None: q.pop(k, None)
        else: q[k] = v
    return pr._replace(query=urllib.parse.urlencode(q)).geturl()

def stopped_within(v, t0, limit):
    while time.time() - t0 < limit:
        if not v.is_alive() or v.bytes_since(time.time() - 1.5) == 0 and time.time() - t0 > 1.5:
            return round(time.time() - t0, 1)
        time.sleep(0.25)
    return None

def http_status(link, ua):
    try:
        r = U.urlopen(U.Request(link, headers={"User-Agent": ua}), timeout=15); n = len(r.read(200_000)); r.close(); return r.status, n
    except urllib.error.HTTPError as e:
        return e.code, 0

def proxy_stop_and_drain(v, user, t0, limit=60):
    """Proxy side: seconds until the proxy holds no client for `user` (it stopped sending).
    Client side: seconds until the player's connection ended, and bytes it still received
    after t0 (data already in socket buffers between proxy and player)."""
    b0 = v.bytes; proxy_stop = None; drained = None
    while time.time() - t0 < limit:
        if proxy_stop is None and not sessions().get(user):
            proxy_stop = round(time.time() - t0, 1)
        if drained is None and (not v.is_alive() or v.ended):
            drained = round(time.time() - t0, 1)
        if proxy_stop is not None and drained is not None: break
        time.sleep(0.25)
    return {"proxy_stopped_sending_after_s": proxy_stop, "player_connection_ended_after_s": drained,
            "bytes_received_after_cutoff": v.bytes - b0}

def t_p5_limits():
    phase("P5-A limits and concurrency")
    # P5.1 max-1: two devices -> second refused; same device -> replaces first
    a1 = Viewer("P5.1_A_dev1_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(4)
    a2 = Viewer("P5.1_A_dev2_ch2", url("A", "live", "POC Channel 2")).start_wait(); time.sleep(2)
    a3 = Viewer("P5.1_A_dev2_movie", url("A", "movie", "POC Movie A")).start_wait(); time.sleep(6)
    s = snapshot("P5.1")
    record("P5.1", "limits", "Max-1 account cannot play two streams at once (second device: live and movie)",
           a1.playing() and a2.status == 503 and a3.status == 503 and s["account_count"].get("A") == 1,
           {"first_playing": a1.playing(), "second_http": a2.status, "third_http": a3.status, "account_count": s["account_count"],
            "upstream": s["upstream"]}, "second/third 503, first unaffected, A=1")
    stop_all(a1, a2, a3); wait_idle()
    a1 = Viewer("P5.1b", url("A", "live", "POC Channel 1"), ua="same-device").start_wait(); time.sleep(5)
    t0 = time.time(); a2 = Viewer("P5.1b", url("A", "live", "POC Channel 2"), ua="same-device").start_wait()
    cut = stopped_within(a1, t0, 10); time.sleep(5); s = snapshot("P5.1b")
    record("P5.1b", "limits", "Max-1 account, same device opens another channel: the new one replaces the old one",
           a2.playing() and cut is not None and s["account_count"].get("A") == 1,
           {"old_stream_cut_after_s": cut, "new_http": a2.status, "new_playing": a2.playing(), "account_count": s["account_count"],
            "upstream": s["upstream"]}, "old stream stopped, new plays, A=1 (never 2)")
    stop_all(a1, a2); wait_idle()
    # P5.2 simultaneous requests from the same account (race)
    for acc, allowed, n in (("A", 1, 10), ("C", 2, 10)):
        names = list(CAT["live"]); vs = [Viewer(f"P5.2_{acc}_{i}", url(acc, "live", names[i % 3])) for i in range(n)]
        barrier = threading.Barrier(n)
        def go(v):
            barrier.wait(); v.run()
        th = [threading.Thread(target=go, args=(v,), daemon=True) for v in vs]
        for t in th: t.start()
        peak = 0; t0 = time.time()
        while time.time() - t0 < 12:
            peak = max(peak, acct_count(acc)); time.sleep(0.3)
        ok200 = sum(1 for v in vs if v.status == 200); s = snapshot(f"P5.2-{acc}")
        playing = sum(1 for v in vs if v.status == 200 and v.bytes_since(time.time() - 4) > 0)
        record(f"P5.2-{acc}", "limits", f"{n} simultaneous play requests from account {acc} (max {allowed})",
               ok200 == allowed and peak <= allowed and playing == allowed,
               {"http": sorted(v.status for v in vs), "accepted": ok200, "playing": playing, "peak_account_count": peak,
                "upstream": s["upstream"]}, f"exactly {allowed} accepted, count never above {allowed}")
        for v in vs: v._halt.set()
        for t in th: t.join(10)
        wait_idle()

def t_p5_sharing():
    phase("P5-B shared live stream ownership")
    o0 = opened()
    a = Viewer("P5.3_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(4)
    b = Viewer("P5.3_B_ch1", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(8)
    s = snapshot("P5.3")
    record("P5.3", "sharing", "Two accounts watch the same live channel through one upstream connection",
           a.playing() and b.playing() and s["upstream"].get("live:ch1") == 1,
           {"upstream": s["upstream"], "upstream_opened": opened_delta(o0), "playing": [a.playing(), b.playing()]}, "1 upstream, both play")
    record("P5.4", "sharing", "Both accounts are counted independently (A=1, B=1)",
           s["account_count"].get("A") == 1 and s["account_count"].get("B") == 1,
           {"account_count": s["account_count"], "proxy_sessions_by_user": s["sessions"]}, "A=1, B=1")
    t0 = time.time(); b.stop(); released = None
    while time.time() - t0 < 20:
        if acct_count("B") == 0: released = round(time.time() - t0, 1); break
        time.sleep(0.25)
    time.sleep(10); s2 = snapshot("P5.5")
    record("P5.5", "sharing", "B disconnects: A keeps playing, B released, A still charged",
           a.playing() and released is not None and s2["account_count"].get("A") == 1 and s2["upstream"].get("live:ch1") == 1,
           {"B_released_after_s": released, "A_playing": a.playing(), "A_kBps_last5s": round(a.bytes_since(time.time() - 5) / 5000, 1),
            "account_count": s2["account_count"], "upstream": s2["upstream"]}, "A unaffected; B count 0 within grace")
    b2 = Viewer("P5.5b_B_ch1", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(5)
    t0 = time.time(); b2.abort(); time.sleep(8)
    record("P5.5b", "sharing", "B drops abruptly (TCP reset) while sharing: A unaffected",
           a.playing() and acct_count("B") == 0 and acct_count("A") == 1,
           {"A_playing": a.playing(), "B_count": acct_count("B"), "A_count": acct_count("A")})
    stop_all(a); wait_idle()

def t_p5_ownership():
    phase("P5-C copied URLs and revocation")
    a = Viewer("P5.6_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(4)
    link = a.final_url; res = {}
    res["other_UA_same_IP"] = http_status(link, "copied-player/1.0")
    res["other_IP_same_UA"] = json.loads(ctl("replay_other_ip", link, a.ua))
    res["other_IP_other_UA"] = json.loads(ctl("replay_other_ip", link, "vlc/3.0"))
    res["token_removed"] = http_status(q_set(link, st=None), a.ua)
    res["forged_token"] = http_status(q_set(link, st="A" * 43), a.ua)
    res["claim_as_B_from_other_device"] = http_status(q_set(link, username=ACC["B"][0], client_id="x"), "B-player")
    other_stream = link.replace(urllib.parse.urlparse(link).path.split("/")[-1], "0" * 32)
    res["token_on_other_stream_id"] = http_status(other_stream, a.ua)
    s = snapshot("P5.6")
    refused = [k for k in res if (res[k][0] if isinstance(res[k], tuple) else res[k].get("http")) in (401, 403)]
    record("P5.6", "ownership", "Copied playback URL fails for other clients, other accounts and other streams",
           len(refused) == len(res) and a.playing() and s["account_count"].get("B", 0) == 0,
           {"results": res, "owner_still_playing": a.playing(), "account_count": s["account_count"],
            "url_shape": urllib.parse.urlparse(link).path.rsplit("/", 1)[0] + "/<stream_id>?st=<256-bit token>"},
           "every attempt 401/403; owner unaffected; nobody else charged")
    # username injection from the owner's own device is ignored for accounting
    a_inj = http_status(q_set(link, username=ACC["B"][0]), a.ua); s = snapshot("P5.6b")
    record("P5.6b", "ownership", "Username / client_id in the playback URL are ignored (not trusted)",
           s["account_count"].get("B", 0) == 0 and s["sessions"].get("B", 0) == 0,
           {"owner_device_with_username_B": a_inj, "account_count": s["account_count"], "proxy_sessions_by_user": s["sessions"]})
    # P5.7 admin revokes the session while it plays
    sid = acct_sessions("A")[0]["sid"]; t0 = time.time()
    U.urlopen(U.Request(f"{PX}/playback/sessions/{sid}?reason=admin_stop", method="DELETE", headers={"X-API-Token": TOKEN}), timeout=10).read()
    cut = stopped_within(a, t0, 10); reuse = http_status(link, a.ua); s = snapshot("P5.7")
    record("P5.7", "ownership", "Revoked session: running stream stops and the URL cannot be reused",
           cut is not None and cut <= 5 and reuse[0] == 403 and s["account_count"].get("A", 0) == 0,
           {"stream_stopped_after_s": cut, "reuse_same_device": reuse, "account_count": s["account_count"]})
    stop_all(a); wait_idle()
    # P5.7b replaced (same-device takeover) session URL cannot be reused
    a1 = Viewer("P5.7b", url("A", "live", "POC Channel 1"), ua="dev-x").start_wait(); time.sleep(3); old = a1.final_url
    a2 = Viewer("P5.7b", url("A", "live", "POC Channel 2"), ua="dev-x").start_wait(); time.sleep(4)
    reuse = http_status(old, "dev-x")
    record("P5.7b", "ownership", "URL of a session replaced by a newer one cannot be reused", reuse[0] == 403 and a2.playing(),
           {"old_url_reuse": reuse, "new_playing": a2.playing(), "A_count": acct_count("A")})
    stop_all(a1, a2); wait_idle()
    # P5.7c password change revokes running sessions
    a = Viewer("P5.7c_A", url("A", "live", "POC Channel 2")).start_wait(); time.sleep(4); link = a.final_url
    t0 = time.time(); out = ctl("setpw_a", "Lab-" + os.urandom(9).hex())
    cut = stopped_within(a, t0, 15); reuse = http_status(link, a.ua)
    old_login, _ = user_api("A")
    ctl("restorepw_a"); new_login, _ = user_api("A")
    record("P5.7c", "ownership", "Changing the account password stops its streams and invalidates its URLs",
           cut is not None and reuse[0] == 403 and old_login == 401 and new_login == 200,
           {"stream_stopped_after_s": cut, "url_reuse": reuse, "login_old_pw_after_change": old_login,
            "login_after_restore": new_login, "editor": out})
    stop_all(a); wait_idle()
    # P5.7d disabling the account stops its streams
    c = Viewer("P5.7d_C", url("C", "movie", "POC Movie B")).start_wait(); time.sleep(4); link = c.final_url
    t0 = time.time(); ctl("disable_c"); m = proxy_stop_and_drain(c, ACC["C"][0], t0); reuse = http_status(link, c.ua); ctl("enable_c")
    record("P5.7d", "ownership", "Disabling the account stops its (VOD) stream and invalidates its URLs",
           m["proxy_stopped_sending_after_s"] is not None and m["proxy_stopped_sending_after_s"] <= 5
           and m["player_connection_ended_after_s"] is not None and reuse[0] == 403,
           {**m, "url_reuse": reuse}, "proxy stops within 5 s; connection closed after in-flight data drains",
           note="bytes_received_after_cutoff = data already in the socket buffers between proxy and player")
    stop_all(c); wait_idle()

def t_p5_expiry():
    phase("P5-D expiry during playback")
    for kind, name in (("live", "POC Channel 3"), ("movie", "POC Movie C")):
        e = Viewer(f"P5.8_E_{kind}", url("E", kind, name)).start_wait(); time.sleep(4); link = e.final_url
        out = json.loads(ctl("expire_e_in", "20")); exp = out["expires_at"]
        while time.time() < exp: time.sleep(0.1)
        playing_at_expiry = e.bytes_since(time.time() - 2) > 0
        m = proxy_stop_and_drain(e, ACC["E"][0], exp)
        reuse = http_status(link, e.ua); st, _ = user_api("E"); n = Viewer(f"P5.8_E_{kind}_new", url("E", kind, name)).start_wait()
        ps = m["proxy_stopped_sending_after_s"]
        record(f"P5.8-{kind}", "expiry", f"Account expires during {kind} playback (policy: proxy stops sending within 5 s of expires_at)",
               playing_at_expiry and ps is not None and ps <= 5 and m["player_connection_ended_after_s"] is not None
               and reuse[0] in (401, 403) and st == 401 and n.status in (401, 403),
               {"playing_at_expiry": playing_at_expiry, **m, "url_reuse": reuse, "login": st, "new_stream_http": n.status},
               note="bytes_received_after_cutoff = data already in the socket buffers between proxy and player")
        stop_all(e, n); ctl("unexpire_e"); wait_idle()

def t_p5_resync():
    phase("P5-E resync during active sessions")
    before = json.loads(ctl("ids"))
    a = Viewer("P5.9_A_ch1", url("A", "live", "POC Channel 1")).start_wait()
    b = Viewer("P5.9_B_movieA", url("B", "movie", "POC Movie A"), rate=150_000).start_wait()
    c = Viewer("P5.9_C_ep", url("C", "episode", "POC Series B S1E2"), rate=150_000).start_wait(); time.sleep(5)
    t0 = time.time(); ctl("resync")
    gaps = {v.label: 0 for v in (a, b, c)}; done_at = None
    while time.time() - t0 < 150:
        for v in (a, b, c):
            if v.bytes_since(time.time() - 3) == 0: gaps[v.label] += 1
        runs = ctl("runs")
        if done_at is None and '"api_refresh"' in runs.splitlines()[-1] and ('"completed"' in runs.splitlines()[-1] or '"finished_at":"' in runs.splitlines()[-1]):
            done_at = round(time.time() - t0, 1)
        if done_at and time.time() - t0 > done_at + 20: break
        time.sleep(1)
    after = json.loads(ctl("ids")); s = snapshot("P5.9")
    alive = {v.label: v.playing() for v in (a, b, c)}
    record("P5.9", "resync", "Re-syncing the catalogue does not interrupt active sessions",
           all(alive.values()) and before == after and all(g <= 2 for g in gaps.values()) and done_at is not None,
           {"sync_finished_after_s": done_at, "still_playing": alive, "stall_samples(>3s without data)": gaps,
            "ids_unchanged": before == after, "account_count": s["account_count"], "last_run": ctl("runs").splitlines()[-1][:200]})
    stop_all(a, b, c); wait_idle()

def t_p5_vod_lifetime():
    phase("P5-F VOD charged for the whole playback")
    # The player downloads the 180 s episode at ~10x real time (it is a fast reader); the
    # proxy finishes sending long before the viewer has watched it.
    v = Viewer("P5.10_B_ep", url("B", "episode", "POC Series A S1E2"), rate=3_000_000).start_wait()
    t0 = time.time(); v.join(120); dl = round(time.time() - t0, 1)
    samples = []
    for at in (30, 90, 150):
        while time.time() - t0 < at: time.sleep(0.5)
        b2 = Viewer(f"P5.10_B_other_{at}", url("B", "movie", "POC Movie A")).start_wait(); b2.stop()
        samples.append({"t": at, "B_count": acct_count("B"), "second_stream_http": b2.status})
    released = None
    while time.time() - t0 < 240:
        if acct_count("B") == 0: released = round(time.time() - t0, 1); break
        time.sleep(1)
    record("P5.10", "accounting", "Fast-downloaded 180 s episode keeps B charged until it could have been watched",
           v.ended and all(x["B_count"] == 1 and x["second_stream_http"] == 503 for x in samples) and released is not None and 175 <= released <= 200,
           {"download_complete_after_s": dl, "samples": samples, "released_after_s": released},
           "count 1 and second stream refused while the media plays; released ~180-190 s")
    wait_idle()

def t_p5_long():
    phase("P5-G long-running playback")
    a = Viewer("P5.11_A_live", url("A", "live", "POC Channel 2")).start_wait(); t0 = time.time(); samples = []
    while time.time() - t0 < 420:
        time.sleep(30); samples.append({"t": round(time.time() - t0), "kBps": round(a.bytes_since(time.time() - 10) / 10000, 1), "A_count": acct_count("A")})
    ok = all(x["kBps"] > 50 and x["A_count"] == 1 for x in samples) and a.playing()
    record("P5.11", "reliability", "Live playback for 7 minutes (far beyond the token's 30 s pending and 15 s hold windows)", ok, {"samples": samples})
    a.stop(); wait_idle()

def t_p5_bruteforce():
    phase("P5-H viewer login guessing")
    u, p = ACC["E"]
    def api(user, pw):
        t = time.time()
        try:
            r = U.urlopen(f"{E}/player_api.php?" + urllib.parse.urlencode({"username": user, "password": pw}), timeout=30)
            code = r.status if b'"auth":1' in r.read() else 401
        except urllib.error.HTTPError as e:
            code = e.code
        return code, round(time.time() - t, 3)
    time.sleep(61)  # start with an empty failure window
    wrong = [api(u, f"wrong-{i}")[1] for i in range(3)]
    unknown = [api(f"nobody-{i}-{time.time()}", "x")[1] for i in range(3)]
    timing_ok = abs(sorted(wrong)[1] - sorted(unknown)[1]) < 0.1
    codes = [api(u, f"guess-{i}") for i in range(20)]
    blocked_right, blocked_t = api(u, p)          # correct password while over the limit
    time.sleep(62)
    after_right, _ = api(u, p)
    record("P5.12", "security", "Viewer password guessing is limited per client and does not reveal which usernames exist",
           timing_ok and blocked_right == 401 and blocked_t < 0.2 and after_right == 200,
           {"wrong_pw_s": wrong, "unknown_user_s": unknown, "guess_codes": sorted({c for c, _ in codes}),
            "correct_pw_while_limited": blocked_right, "limited_reply_s": blocked_t, "correct_pw_after_60s": after_right},
           "unknown user and wrong password take the same time; over 20 failures/min even the right password is refused fast; works again after the window")

def main():
    for k in "ABCDEL":
        pass
    AUTH_ID.update(json.loads(os.environ["AUTH_IDS"]))
    load_catalogue()
    sel = sys.argv[1:] or ["login", "simultaneous", "accounting", "formats", "security", "load"]
    for name in sel:
        {"login": t_login, "simultaneous": t_simultaneous, "accounting": t_accounting, "formats": t_formats,
         "hls": t_hls_live, "security": t_security, "load": t_load,
         "load50": lambda: t_load(50, 60), "p5limits": t_p5_limits, "p5sharing": t_p5_sharing,
         "p5ownership": t_p5_ownership, "p5expiry": t_p5_expiry, "p5resync": t_p5_resync,
         "p5vod": t_p5_vod_lifetime, "p5long": t_p5_long, "liveidle": t_live_idle, "liveidle20": lambda: t_live_idle(20), "p5bruteforce": t_p5_bruteforce}[name]()
    print("\nSUMMARY"); [print(f"  {r['status']:11s} {r['id']:8s} {r['title']}") for r in RESULTS]

if __name__ == "__main__":
    main()
