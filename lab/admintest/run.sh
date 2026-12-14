#!/bin/bash
# Admin-password tests in a throwaway project. Never prints the generated password.
set -u; cd "$(dirname "$0")"; export PGPW=$(openssl rand -hex 16)
PATCHED=m3u-poc/m3u-editor:lab
ORIG=sparkison/m3u-editor:0.14.9@sha256:4fb35fa6cd2f4d5c76370c455980ecc0a1c187238676fc0ec036e146312716f9
up() { EDITOR_IMAGE=$1 docker compose up -d >/dev/null 2>&1; for i in $(seq 150); do [ "$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:36410/login)" = 200 ] && [ "$(docker logs m3u-admintest-editor 2>&1 | grep -c "${2:-security_hardening}")" -ge 2 ] && sleep 5 && return 0; sleep 2; done; echo "editor not up"; docker logs --tail 30 m3u-admintest-editor; return 1; }
down() { EDITOR_IMAGE=x docker compose down ${1:-} >/dev/null 2>&1; }
db() { docker exec m3u-admintest-editor sh -c 'cd /var/www/html && php artisan tinker --execute="$0"' "$1" 2>/dev/null | tail -1; }
state() { db '$u=App\Models\User::where("name","admin")->first(); $f="/var/www/config/initial-admin-password"; echo json_encode(["admin_admin_works"=>Hash::check("admin",$u->password),"must_change"=>(bool)$u->must_change_password,"pw_file"=>file_exists($f),"pw_file_mode"=>file_exists($f)?substr(sprintf("%o",fileperms($f)),-4):null,"file_pw_works"=>file_exists($f)&&Hash::check(trim(file_get_contents($f)),$u->password)]);'; }
filepw() { docker exec m3u-admintest-editor cat /var/www/config/initial-admin-password; }
echo "== A. fresh install, patched image"; down -v; rm -rf config; mkdir config
up $PATCHED || exit 1; echo "state: $(state)"
node login.js admin A1_admin_admin; node login.js "$(filepw)" A2_generated_pw
echo "== B. upgrade: original 0.14.9 fresh install, then patched image on the same data"; down -v; rm -rf config; mkdir config
up $ORIG create_admin_user || exit 1; echo "original state: $(db 'echo json_encode(["admin_admin_works"=>Hash::check("admin",App\Models\User::where("name","admin")->first()->password)]);')"
node login.js admin B1_original_admin_admin
down; up $PATCHED || exit 1; echo "after upgrade: $(state)"
node login.js admin B2_upgraded_admin_admin; node login.js "$(filepw)" B3_upgraded_generated_pw
echo "== C. change the generated password through the forced-change dialog"; down -v; rm -rf config; mkdir config
up $PATCHED || exit 1
openssl rand -hex 12 > newpw.txt; chmod 600 newpw.txt
node profile.js "$(filepw)" "$(cat newpw.txt)" | sed 's/"fields[^]]*\],"buttons[^]]*\],//'
docker cp newpw.txt m3u-admintest-editor:/tmp/newpw.txt
echo "after change: $(db '$u=App\Models\User::where("name","admin")->first(); echo json_encode(["must_change"=>(bool)$u->must_change_password,"new_pw_works"=>Hash::check(trim(file_get_contents("/tmp/newpw.txt")),$u->password),"initial_pw_works"=>Hash::check(trim(file_get_contents("/var/www/config/initial-admin-password")),$u->password)]);')"
node login.js "$(cat newpw.txt)" C2_login_after_change
rm -f newpw.txt
down -v; rm -rf config
