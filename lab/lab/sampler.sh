#!/bin/sh
# docker stats every 5 s for the 4 lab containers -> evidence/stats.csv
while true; do
  docker stats --no-stream --format "$(date -u +%H:%M:%S),{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.NetIO}},{{.PIDs}}" m3u-poc-editor m3u-poc-proxy m3u-poc-redis m3u-poc-origin >> "$1" 2>/dev/null
  sleep 4
done
