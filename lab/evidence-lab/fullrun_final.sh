#!/bin/sh
# Final regression run on the final lab images (sequential), one log per group.
cd "$(dirname "$0")/.."
L=evidence-lab/fullrun.log
setout() {  # playlist Xtream output format + catalogue re-sync (lab precondition for 5.2)
  docker exec -e OUT_FMT=$1 m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/set_output.php >> $L 2>&1
  for i in $(seq 60); do sleep 3
    u=$(docker exec m3u-poc-editor sh -c 'cd /var/www/html && php artisan tinker --execute="echo App\Models\Channel::find(1)->url;"' 2>/dev/null | tail -1)
    case "$u" in *.$1) echo "$(date -u +%H:%M:%S) output=$1 active" >> $L; return;; esac
  done; echo "$(date -u +%H:%M:%S) output=$1 NOT active" >> $L
}
run() { echo "$(date -u +%H:%M:%S) START $1" >> $L; lab/run2.sh $1 > evidence-lab/run_$1.log 2>&1; echo "$(date -u +%H:%M:%S) END $1 rc=$?" >> $L; }
for t in login simultaneous accounting formats; do run $t; done
setout m3u8; sleep 20; run hls; setout ts
for t in security p5limits p5sharing p5ownership p5expiry p5resync p5vod p5long p5bruteforce load load50; do run $t; done
lab/logleak.sh > evidence-lab/logleak_final.txt 2>&1
echo DONE >> $L
