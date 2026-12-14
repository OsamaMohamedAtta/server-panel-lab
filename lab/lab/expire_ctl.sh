#!/bin/sh
# when the harness asks (flag file), expire viewer E through the editor's own model
while true; do
  if [ -f "$1/expire_E.flag" ]; then
    docker exec m3u-poc-editor php /tmp/lab/boot.php /tmp/lab/expire_e.php >> "$1/expire_ctl.log" 2>&1
    rm -f "$1/expire_E.flag"
  fi
  sleep 1
done
