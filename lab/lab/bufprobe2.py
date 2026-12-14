import sys, time, json, os, subprocess
sys.argv = ["x"]; exec(open("/lab/itest.py").read().split("def main():")[0])
AUTH_ID.update(json.loads(os.environ["AUTH_IDS"])); load_catalogue()
v = Viewer("buf2_B_movieA", url("B", "movie", "POC Movie A")).start_wait()
t0 = time.time(); extra = None
while v.is_alive() and time.time() - t0 < 200:
    s = sessions(); st = ostats(); n = acct_count("B")
    print(f"t={time.time()-t0:5.1f}s viewer={v.bytes/1e6:5.1f}MB origin_served={st['bytes_served'].get('movie:1001',0)/1e6:5.1f}MB "
          f"origin_active={st['active'].get('movie:1001',0)} sessions_B={s.get(ACC['B'][0],0)} account_count_B={n}", flush=True)
    if n == 0 and extra is None and v.playing():
        extra = Viewer("buf2_B_ch1", url("B", "live", "POC Channel 1")).start_wait(); time.sleep(5)
        print(f"   B (max 1) opens a 2nd stream while movie still playing uncounted: http={extra.status} playing={extra.playing()} movie_playing={v.playing()} account_count_B={acct_count('B')}", flush=True)
    time.sleep(10)
stop_all(v, *( [extra] if extra else []))
