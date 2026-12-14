import json, os, threading, time, urllib.request as U
E = "http://m3u-editor:36400"; T = os.environ["M3U_PROXY_TOKEN"]
def pj(p): return json.load(U.urlopen(U.Request("http://m3u-proxy:38085" + p, headers={"X-API-Token": T}), timeout=10))
u, p = os.environ["VIEWER_A_USER"], os.environ["VIEWER_A_PASS"]
r = U.urlopen(f"{E}/live/{u}/{p}/1.ts", timeout=20); print("final url:", r.geturl().replace(u, "<A>")); got = 0
t0 = time.time()
while time.time() - t0 < 6: got += len(r.read(65536))
print("bytes", got)
s = pj("/stats/streams")["streams"]
for x in s:
    if x["client_count"]: print(json.dumps({k: v for k, v in x.items() if k not in ("failover_urls",)})[:1500])
print("clients:", json.dumps(pj("/clients"))[:900])
print("by-metadata A:", json.dumps(pj("/streams/by-metadata?field=playlist_auth_id&value=1&active_only=true"))[:700])
print("origin:", json.load(U.urlopen("http://test-origin:8080/stats"))["active"])
r.close(); t1 = time.time()
for i in range(40):
    n = pj("/streams/by-metadata?field=playlist_auth_id&value=1&active_only=true").get("total_matching")
    oa = json.load(U.urlopen("http://test-origin:8080/stats"))["active"].get("live:ch1", 0)
    if not n and not oa: print(f"cleaned after {time.time()-t1:.1f}s"); break
    time.sleep(1)
else: print("still active after 40s", n, oa)
