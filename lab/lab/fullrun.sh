#!/bin/sh
# Complete regression run on the patched build (sequential), one log per group.
cd "$(dirname "$0")/.."
for t in login simultaneous accounting formats hls security p5limits p5sharing p5ownership p5expiry p5resync p5vod p5long load load50; do
  echo "$(date -u +%H:%M:%S) START $t" >> evidence-lab/fullrun.log
  lab/run2.sh $t > evidence-lab/run_$t.log 2>&1
  echo "$(date -u +%H:%M:%S) END $t rc=$?" >> evidence-lab/fullrun.log
done
echo DONE >> evidence-lab/fullrun.log
