import sys, time, json, os
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
v = Viewer("buf_C_ep", url("C", "episode", "POC Series B S1E3")).start_wait()
t0 = time.time()
while v.is_alive() and time.time() - t0 < 120:
    s = sessions(); st = ostats()
    print(f"t={time.time()-t0:5.1f}s viewer_bytes={v.bytes/1e6:5.1f}MB origin_active={st['active'].get('episode:3203',0)} "
          f"origin_served={st['bytes_served'].get('episode:3203',0)/1e6:5.1f}MB proxy_sessions_C={s.get(ACC['C'][0],0)} account_count_C={acct_count('C')}", flush=True)
    time.sleep(5)
# while C is still playing and uncounted, can C start a 3rd stream (max 2)?
v2 = Viewer("buf_C_ch1", url("C", "live", "POC Channel 1")).start_wait()
v3 = Viewer("buf_C_ch2", url("C", "live", "POC Channel 2")).start_wait(); time.sleep(5)
print("C streams playing:", v.playing(), v2.status, v2.playing(), v3.status, v3.playing(), "account_count_C", acct_count("C"))
stop_all(v, v2, v3)
