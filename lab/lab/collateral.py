import sys, time, json, os
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
def case(tid, title, a, b, how):
    a.start_wait(); time.sleep(3); b.start_wait(); time.sleep(10)
    s0 = snapshot(tid + "-before")
    (a.abort if how == "abort" else a.stop)(); time.sleep(12)
    s1 = snapshot(tid + "-after")
    ok = b.playing() and b.error is None
    record(tid, "accounting", title, ok, {"before": {k: s0[k] for k in ("upstream", "sessions", "account_count")},
           "after_first_viewer_left": {k: s1[k] for k in ("upstream", "sessions", "account_count")},
           "other_viewer_still_playing": b.playing(), "other_viewer_error": b.error}, "other viewer unaffected; upstream kept for it")
    b.stop(); wait_idle()
case("4.11a", "Shared live ch1: first viewer (A, owner of the upstream) STOPS; does B continue?",
     Viewer("4.11a_A", url("A", "live", "POC Channel 1")), Viewer("4.11a_B", url("B", "live", "POC Channel 1")), "stop")
case("4.11b", "Shared live ch1: first viewer (A) DISCONNECTS abruptly; does B continue?",
     Viewer("4.11b_A", url("A", "live", "POC Channel 1")), Viewer("4.11b_B", url("B", "live", "POC Channel 1")), "abort")
case("4.11c", "Same movie: B disconnects abruptly; does E continue?",
     Viewer("4.11c_B", url("B", "movie", "POC Movie B")), Viewer("4.11c_E", url("E", "movie", "POC Movie B")), "abort")
