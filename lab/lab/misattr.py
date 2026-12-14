import sys, time, json, os
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
a = Viewer("4.12_A_ch1", url("A", "live", "POC Channel 1")).start_wait(); time.sleep(3)
b = Viewer("4.12_B_ch1", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(5)
a.stop(); time.sleep(10)
a2 = Viewer("4.12_A_ch2", url("A", "live", "POC Channel 2")).start_wait(); time.sleep(5)
s = snapshot("4.12")
b2 = Viewer("4.12_B_ch3", url("B", "live", "POC Channel 3")).start_wait(); time.sleep(5)
s2 = snapshot("4.12b")
record("4.12", "accounting", "Misattribution: A (max 1) left a shared channel that B still watches; can A start another channel?",
       a2.status == 200, {"A_sessions": s["sessions"].get("A", 0), "A_charged": s["account_count"].get("A", 0), "A_new_stream_http": a2.status,
                          "B_watching_A_charged_stream_then_opens_2nd": b2.status, "account_count_after": s2["account_count"], "sessions_after": s2["sessions"]},
       "A allowed (A has no session); B refused a 2nd stream (B max 1)")
stop_all(a2, b, b2); wait_idle()
