#!/bin/bash
# Scan proxy/editor logs for secrets. Prints counts only, never the secret values.
cd "$(dirname "$0")/.."; set -a; . ./.env; set +a
PU=$(grep -o "'username' => '[^']*'" lab/create_playlist.php | head -1 | cut -d"'" -f4)
PP=$(grep -o "'password' => '[^']*'" lab/create_playlist.php | head -1 | cut -d"'" -f4)
T=$(mktemp -d)
docker logs m3u-poc-proxy > $T/proxy.log 2>&1
docker logs m3u-poc-editor > $T/editor.log 2>&1
docker exec m3u-poc-editor sh -c 'cat /var/www/html/storage/logs/*.log /var/log/nginx/*.log 2>/dev/null; cat /var/www/log/*.log 2>/dev/null' > $T/editor-files.log 2>&1
docker exec m3u-poc-proxy sh -c 'cat /app/logs/*.log 2>/dev/null' > $T/proxy-files.log 2>&1
printf "%-16s" "pattern"; for f in proxy editor editor-files proxy-files; do printf "%14s" $f; done; echo
chk() { name=$1; pat=$2; printf "%-16s" "$name"; for f in proxy editor editor-files proxy-files; do printf "%14s" $(grep -c -F -- "$pat" $T/$f.log); done; echo; }
chkre() { name=$1; pat=$2; printf "%-16s" "$name"; for f in proxy editor editor-files proxy-files; do printf "%14s" $(grep -c -E -- "$pat" $T/$f.log); done; echo; }
chk provider_user "$PU"; chk provider_pass "$PP"; chk origin_host "test-origin"
for v in A B C D E L; do eval p=\$VIEWER_${v}_PASS; chk viewer_${v}_pass "$p"; done
chk admin_pass "$ADMIN_NEW_PASSWORD"; chk proxy_token "$M3U_PROXY_TOKEN"; chk pg_password "$PG_PASSWORD"; chk redis_password "$REDIS_PASSWORD"
chkre session_token '[?&]st=[A-Za-z0-9_-]{20,}'; chkre sealed_url '[?&]ue=[A-Za-z0-9_-]{20,}'
printf "%-16s" "lines"; for f in proxy editor editor-files proxy-files; do printf "%14s" $(wc -l < $T/$f.log); done; echo
rm -rf $T
