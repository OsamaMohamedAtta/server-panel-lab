#!/bin/bash
# Host-side lab controller. The harness (in poc-client) cannot reach Docker, so it drops
# request files into evidence-lab/ctl/<id>.req ("<action> [args...]"); this loop runs a
# whitelisted action through the editor's own models (or from a second container) and
# writes <id>.done with the output.
OUT="$1"; mkdir -p "$OUT/ctl"; set -a; . "$(dirname "$0")/../.env"; set +a
while true; do
  for req in "$OUT"/ctl/*.req; do
    [ -e "$req" ] || continue
    id=$(basename "$req" .req); read -r action a1 a2 < "$req"; rm -f "$req"
    case "$action" in
      expire_e)      res=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/expire_e.php 2>&1) ;;
      expire_e_in)   res=$(docker exec -e SECS="$a1" m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/expire_e_in.php 2>&1) ;;
      unexpire_e)    res=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/unexpire_e.php 2>&1) ;;
      resync)        res=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/resync.php 2>&1) ;;
      runs)          res=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/runs.php 2>&1 | tail -3) ;;
      ids)           res=$(docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/ids.php 2>&1) ;;
      setpw_a)       res=$(docker exec -e NEWPW="$a1" m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/setpw_a.php 2>&1) ;;
      restorepw_a)   res=$(docker exec -e NEWPW="$VIEWER_A_PASS" m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/setpw_a.php 2>&1) ;;
      disable_c)     res=$(docker exec -e EN=0 m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/enable_c.php 2>&1) ;;
      enable_c)      res=$(docker exec -e EN=1 m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/enable_c.php 2>&1) ;;
      replay_other_ip) res=$(docker exec m3u-poc-origin python3 -c '
import sys,urllib.request as U,urllib.error as E,json,socket
u,ua=sys.argv[1],sys.argv[2]
try:
    r=U.urlopen(U.Request(u,headers={"User-Agent":ua}),timeout=15); n=len(r.read(300000)); print(json.dumps({"http":r.status,"bytes":n,"src_ip":socket.gethostbyname(socket.gethostname())}))
except E.HTTPError as e: print(json.dumps({"http":e.code,"bytes":0,"body":e.read()[:120].decode(),"src_ip":socket.gethostbyname(socket.gethostname())}))
except Exception as e: print(json.dumps({"http":None,"error":repr(e)[:120]}))' "$a1" "$a2" 2>&1) ;;
      *) res="unknown action" ;;
    esac
    printf '%s\n' "$res" > "$OUT/ctl/$id.tmp" && mv "$OUT/ctl/$id.tmp" "$OUT/ctl/$id.done"
  done
  sleep 0.5
done
