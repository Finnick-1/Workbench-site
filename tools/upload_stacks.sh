#!/usr/bin/env bash
# Upload the Stacks data files (built by tools/build_stacks.py) to Cloudflare R2 under stacks/, served at
# https://img.workbenchideas.com/stacks/. Usage: bash tools/upload_stacks.sh DIR
# Needs a Cloudflare token with "Workers R2 Storage: Edit" in CF_TOKEN (Claude sessions: any value).
set -u
DIR=${1:?folder of built files}
U="https://api.cloudflare.com/client/v4/accounts/9328f2664183b4b6bd2dde75fc60f126/r2/buckets/workbench-drawings/objects/stacks"
put() { local f=$1 n c; n=$(basename "$f")
  for t in 1 2 3; do
    c=$(curl -s -o /dev/null -w "%{http_code}" -X PUT "$U/$n" -H "Authorization: Bearer ${CF_TOKEN:-x}" -H "Content-Type: application/octet-stream" -H "Cache-Control: $2" --data-binary @"$f")
    [ "$c" = 200 ] && return 0; sleep 3
  done; echo "FAIL $n ($c)"; return 1; }
export -f put; export U
# data files first (the page asks for them with ?v=<build>, so they can be cached for a long time), meta.json last
# figure sheets (f<n>.webp): slots never move, but the last sheet grows, so a one-day cache
if ls "$DIR"/f*.webp >/dev/null 2>&1; then ls "$DIR"/f*.webp | xargs -P 8 -I{} bash -c 'put "{}" "public, max-age=86400"' || exit 1; fi
if ! ls "$DIR"/*.gz >/dev/null 2>&1; then echo "figure sheets uploaded"; exit 0; fi
ls "$DIR"/*.gz | xargs -P 8 -I{} bash -c 'put "{}" "public, max-age=604800"' || exit 1
put "$DIR/meta.json" "public, max-age=60" && echo "stacks data uploaded"
