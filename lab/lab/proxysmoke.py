import json, os, urllib.request, threading, time
P="http://m3u-proxy:38085"; T=os.environ["M3U_PROXY_TOKEN"]
def api(m, path, body=None):
    r=urllib.request.Request(P+path, method=m, data=json.dumps(body).encode() if body is not None else None,
        headers={"X-API-Token":T,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as f: return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:200]
def get(path, ua="ua-A", n=200000, hdrs=None):
    h={"User-Agent":ua}; h.update(hdrs or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(P+path, headers=h), timeout=10) as f:
            return f.status, len(f.read(n))
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:120]
    except Exception as e: return "exc", str(e)[:80]
st, s = api("POST","/streams",{"url":"http://test-origin:8080/live/poc/synthetic-test-only/1.ts"}); print("stream",st)
sid_stream = s["stream_id"]
# my IP as seen by proxy = this container (not a trusted proxy)
import socket; ip=socket.gethostbyname(socket.gethostname())
print("no token:", get(f"/stream/{sid_stream}"))
st,ses=api("POST","/playback/sessions",{"owner":"t:1","label":"t1","max_connections":1,"client_ip":ip,"user_agent":"ua-A","kind":"live"}); print("issue",st)
tok=ses["token"]
print("unbound:", get(f"/stream/{sid_stream}?st={tok}"))
print("bind", api("POST",f"/playback/sessions/{ses['sid']}/bind",{"stream_id":sid_stream}))
print("rebind", api("POST",f"/playback/sessions/{ses['sid']}/bind",{"stream_id":"x"})[0])
print("ok:", get(f"/stream/{sid_stream}?st={tok}"))
print("other UA:", get(f"/stream/{sid_stream}?st={tok}", ua="ua-B"))
print("spoof XRI:", get(f"/stream/{sid_stream}?st={tok}", hdrs={"X-Real-IP":"1.2.3.4"}))
print("2nd issue max1 other device:", api("POST","/playback/sessions",{"owner":"t:1","max_connections":1,"client_ip":ip,"user_agent":"ua-B"})[0])
print("owner:", api("GET","/playback/owners/t:1"))
print("revoke", api("DELETE",f"/playback/sessions/{ses['sid']}"))
print("after revoke:", get(f"/stream/{sid_stream}?st={tok}"))
