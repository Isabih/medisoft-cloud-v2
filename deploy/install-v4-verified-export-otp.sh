#!/usr/bin/env bash
# Run as medisoft after merging the feature branch.
set -eo pipefail
cd /opt/medisoft-v4
[[ "$(id -un)" == medisoft ]] || { echo "Run as medisoft"; exit 1; }
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo "Review tracked changes first"; exit 1; }
SITE=/etc/nginx/sites-available/medisoft-v4
SNIPPET=/etc/nginx/snippets/medisoft-v4-downloads-otp.conf
ROOT=/var/www/medisoft-v4
BACKUP="/var/backups/medisoft-v4-otp-$(date +%Y%m%d-%H%M%S)"
sudo -u medisoft test -r /etc/medisoft-v4/export.cnf
sudo -u medisoft test -w /srv/health-center-manual-dump/exports
(
 cd backend
 .venv/bin/python -m compileall -q app scripts
 .venv/bin/python - <<'PY'
from app.main import app
from app.services.export_freshness import classify
assert [classify(x) for x in (-1,0,21600,21601,86399,86400)] == ["unknown","green","green","blue","blue","red"]
routes={(r.path,m) for r in app.routes for m in getattr(r,"methods",())}
assert ("/api/v1/backups/export-freshness/{center_id}","GET") in routes
assert ("/api/v1/backups/access/otp","POST") in routes
assert ("/api/v1/backups/download/{center_id}/{kind}","POST") in routes
assert ("/api/v1/backups/download/{center_id}/{kind}","GET") not in routes
print("Backend import, routes and freshness boundaries passed")
PY
)
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
nvm use 22
VITE_API_BASE_URL="/api/v1" VITE_ROUTER_BASENAME="/" VITE_PUBLIC_BASE="/" nice -n 10 npm run build
test -s dist/index.html
if [[ "$*" != "--apply" ]]; then
 echo "Build checks passed. Live services unchanged. Review before running with --apply."
 exit 0
fi
sudo install -d -m 700 "$BACKUP"
sudo cp -a "$SITE" "$BACKUP/site.conf"
sudo cp -a "$ROOT" "$BACKUP/frontend"
if sudo test -e "$SNIPPET"; then sudo cp -a "$SNIPPET" "$BACKUP/snippet.conf"; fi
sudo install -m 644 deploy/nginx/medisoft-v4-downloads.conf "$SNIPPET"
restore_nginx(){
 sudo cp -a "$BACKUP/site.conf" "$SITE"
 if sudo test -e "$BACKUP/snippet.conf"; then
   sudo cp -a "$BACKUP/snippet.conf" "$SNIPPET"
 else
   sudo rm -f "$SNIPPET"
 fi
}
if ! sudo python3 - "$SITE" "$SNIPPET" <<'PY'
from pathlib import Path
import sys,re
p=Path(sys.argv[1]); snippet=sys.argv[2]; s=p.read_text()
assert len(re.findall(r'(?m)^[ \t]*server\s*\{[ \t]*$',s))==1, "Unexpected site layout"
assert re.search(r'(?m)^\s*listen\s+100\.76\.128\.122:8094\s+ssl\s*;',s), "Private HTTPS listener missing"
include=f"    include {snippet};"
if include not in s:
    heads=[
        'location = /api/v1/backups/export {',
        'location ~ "^/api/v1/backups/(export/export-[a-z0-9_]{8}|download/[0-9a-fA-F-]{36}/(hourly|nightly))$" {',
    ]
    for head in heads:
        pat=r'(?m)^([ \t]*)'+re.escape(head)+r'[ \t]*\n(?s:.*?)^\1\}[ \t]*\n'
        s,n=re.subn(pat,'',s)
        assert n==1, "Expected old export route missing or repeated: "+head
    s=re.sub(r'(?m)^([ \t]*)server\s*\{[ \t]*$',lambda m:m.group(0)+"\n"+include,s,count=1)
    p.write_text(s)
PY
then
 restore_nginx
 echo "Stopped: site differs from known configuration. No Nginx reload."
 exit 1
fi
if ! sudo nginx -t; then restore_nginx; exit 1; fi
sudo rsync -a --delete --chown=root:www-data --chmod=D755,F644 dist/ "$ROOT/"
if ! sudo systemctl restart medisoft-v4-backend; then
 restore_nginx
 sudo rsync -a --delete "$BACKUP/frontend/" "$ROOT/"
 echo "Backend restart failed. Backend source requires manual rollback."
 exit 1
fi
ok=0
for i in $(seq 1 30); do
 if curl -fsS --max-time 3 http://127.0.0.1:8004/api/v1/health >/dev/null; then ok=1; break; fi
 sleep 2
done
if [[ "$ok" != 1 ]]; then
 restore_nginx
 sudo rsync -a --delete "$BACKUP/frontend/" "$ROOT/"
 echo "Backend health failed. Backend source requires manual rollback."
 exit 1
fi
sudo systemctl reload nginx
echo "V4 updated. Backup: $BACKUP"
echo "Sign in again, register a recipient and test one export. End-to-end validation is still required."
