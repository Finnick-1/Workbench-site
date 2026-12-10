#!/usr/bin/env bash
# Upload new drawing sheets (img/*.webp) to Cloudflare R2 (bucket workbench-drawings, served at
# https://img.workbenchideas.com/). The sheets are NOT kept in this repo: GitHub Pages caps a site at 1 GB.
# Run after tools/sheets.py has written new sheets into img/, before committing. Needs a Cloudflare token
# with "Workers R2 Storage: Edit" in CF_TOKEN (Claude sessions: any value, the proxy fills it in).
set -u
ACCOUNT=9328f2664183b4b6bd2dde75fc60f126
U="https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/r2/buckets/workbench-drawings/objects"
fail=0
for f in img/*.webp; do
  [ -e "$f" ] || { echo "no sheets in img/"; exit 0; }
  n=$(basename "$f"); ok=0
  for t in 1 2 3; do
    c=$(curl -s -o /dev/null -w "%{http_code}" -X PUT "$U/$n" -H "Authorization: Bearer ${CF_TOKEN:-x}" -H "Content-Type: image/webp" -H "Cache-Control: public, max-age=31536000, immutable" --data-binary @"$f")
    [ "$c" = 200 ] && { ok=1; break; }; sleep 3
  done
  [ $ok = 1 ] && rm "$f" || { echo "FAIL $n ($c)"; fail=1; }
done
[ $fail = 0 ] && echo "all sheets uploaded; img/ holds only the sprite map" || exit 1
