import sys, time, json, os
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
class NR(U.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
for route in (os.environ.get("ROUTES") or "via-editor-nginx,direct-to-proxy").split(","):
    link = url("B", "movie", "POC Movie A")
    if route == "direct-to-proxy":
        try: U.build_opener(NR).open(link, timeout=20)
        except urllib.error.HTTPError as e: link = e.headers["Location"].replace("http://m3u-editor:36400/m3u-proxy", PX)
    v = Viewer(f"pause90_{route}", link).start_wait(); time.sleep(10)
    v.pause(); time.sleep(90); v.resume(); time.sleep(15)
    print(json.dumps({"route": route, "pause_s": 90, "bytes_10s_after_resume": v.bytes_since(time.time() - 10), "ended": v.ended, "error": v.error}))
    v.stop(); wait_idle(60)
