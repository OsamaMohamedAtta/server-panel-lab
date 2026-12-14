import os, json, re, base64, urllib.request as U, urllib.parse as P
u, p = os.environ["VIEWER_A_USER"], os.environ["VIEWER_A_PASS"]
def g(a, **k): return json.load(U.urlopen("http://m3u-editor:36400/player_api.php?" + P.urlencode({"username": u, "password": p, "action": a, **k})))
icons = [x.get("stream_icon") for x in g("get_vod_streams")] + [x.get("stream_icon") for x in g("get_live_streams")] + [x.get("cover") for x in g("get_series")]
icons = [i for i in icons if i]
out = {"icons": len(icons), "all_via_logo_proxy": all("/logo-proxy/" in i for i in icons), "decodable_to_host": 0, "shape": re.sub(r"/logo-proxy/([^/]{8})[^/]*", r"/logo-proxy/\1…", re.sub(r"//[^/]+", "//<editor>", icons[0]))}
for i in icons:
    for seg in i.split("/"):
        for cand in (seg, seg.lstrip("x")):
            try:
                d = base64.urlsafe_b64decode(cand + "=" * (-len(cand) % 4))
            except Exception:
                continue
            if b"test-origin" in d or b"http" in d:
                out["decodable_to_host"] += 1
st = []
for i in icons[:3]:
    try: st.append(U.urlopen(i, timeout=10).status)
    except Exception as e: st.append(repr(e)[:40])
out["fetch_status"] = st
print(json.dumps(out))
