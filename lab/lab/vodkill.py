import sys, time, json; sys.argv=["x"]; sys.path.insert(0,"/lab")
import itest as T
T.AUTH_ID.update(json.loads(T.os.environ["AUTH_IDS"])); T.load_catalogue()
c = T.Viewer("vk_C", T.url("C","movie","POC Movie B")).start_wait(); time.sleep(6)
t0=time.time(); print("disable", T.ctl("disable_c"))
for i in range(40):
    time.sleep(1); print(round(time.time()-t0), "alive", c.is_alive(), "kB last1s", round(c.bytes_since(time.time()-1)/1000), "total", c.bytes, "err", c.error, flush=True)
    if not c.is_alive(): break
c.stop(); T.ctl("enable_c")
