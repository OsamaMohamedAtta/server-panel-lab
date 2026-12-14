import json, os, urllib.request as U, urllib.parse as P
E = "http://m3u-editor:36400"
def acc(k): return os.environ[f"VIEWER_{k}_USER"], os.environ[f"VIEWER_{k}_PASS"]
def api(k, action=None, **kw):
    u, p = acc(k); q = {"username": u, "password": p, **({"action": action} if action else {}), **kw}
    with U.urlopen(f"{E}/player_api.php?" + P.urlencode(q), timeout=30) as r: return json.load(r)
class NR(U.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
op = U.build_opener(NR)
for k in "AD":
    try: ui = api(k).get("user_info", {})
    except U.HTTPError as e: print(k, "HTTP", e.code, e.read()[:120]); continue
    print(k, {x: ui.get(x) for x in ("auth", "status", "exp_date", "max_connections", "active_cons")})
live = api("A", "get_live_streams"); vod = api("A", "get_vod_streams"); ser = api("A", "get_series")
print("A sees live", [(s["stream_id"], s["name"]) for s in live]); print("vod", [(s["stream_id"], s["name"], s.get("container_extension")) for s in vod])
print("series", [(s["series_id"], s["name"]) for s in ser])
si = api("A", "get_series_info", series_id=ser[-1]["series_id"])
print("series_info B seasons", [s.get("season_number") for s in si.get("seasons", [])], {k: [(e["id"], e.get("container_extension")) for e in v] for k, v in si["episodes"].items()})
u, p = acc("A")
for path in (f"live/{u}/{p}/{live[0]['stream_id']}.ts", f"movie/{u}/{p}/{vod[0]['stream_id']}.{vod[0]['container_extension']}"):
    try:
        r = op.open(f"{E}/{path}", timeout=20); print(path.split('/')[0], r.status, r.headers.get("Content-Type")); r.close()
    except U.HTTPError as e:
        print(path.split('/')[0], e.code, (e.headers.get("Location") or "")[:160])
