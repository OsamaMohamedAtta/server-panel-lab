import os, json, re, urllib.request as U, urllib.parse as P
u, p = os.environ["VIEWER_A_USER"], os.environ["VIEWER_A_PASS"]
def g(a, **k): return json.load(U.urlopen("http://m3u-editor:36400/player_api.php?" + P.urlencode({"username": u, "password": p, "action": a, **k})))
def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items(): yield from walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for v in o: yield from walk(v, path + "[]")
    elif isinstance(o, str) and any(s in o for s in ("test-origin", "synthetic-test-only", "/poc/")): yield path
out = {}
for a, k in (("get_live_streams", {}), ("get_vod_streams", {}), ("get_series", {}), ("get_vod_info", {"vod_id": 4}), ("get_series_info", {"series_id": 2})):
    hits = sorted(set(walk(g(a, **k))))
    if hits: out[a] = hits
icon = g("get_vod_streams")[0]["stream_icon"]
print(json.dumps({"leaking_fields": out or "none", "vod_icon_url_shape": re.sub(r"//[^/]+", "//<host>", icon)[:90]}))
r = U.urlopen(icon, timeout=10); print("proxied icon:", r.status, r.headers.get("Content-Type"), len(r.read()), "bytes")
