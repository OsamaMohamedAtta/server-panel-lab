import sys, time, json, os
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
for kind, acc, name in (("movie", "B", "POC Movie A"), ("live", "A", "POC Channel 1")):
    v = Viewer(f"pause_{kind}", url(acc, kind, name)).start_wait(); time.sleep(10)
    v.pause(); time.sleep(60); s = snapshot(f"paused-{kind}")
    v.resume(); time.sleep(15); r = v.bytes_since(time.time() - 10)
    print(json.dumps({"kind": kind, "CLIENT_TIMEOUT": os.environ.get("CT"), "bytes_10s_after_resume": r, "ended": v.ended,
                      "error": v.error, "sessions_while_paused": s["sessions"], "account_count_while_paused": s["account_count"],
                      "upstream_while_paused": s["upstream"]}))
    v.stop(); wait_idle(60)
