#!/usr/bin/env bash
# Upload one library's data files (built by tools/build_intel.py and the like) to Cloudflare R2 under NAME/, served at
# https://img.workbenchideas.com/NAME/. Usage: bash tools/upload_lib.sh DIR NAME   (NAME: intel, ...)
# Needs a Cloudflare token with "Workers R2 Storage: Edit" in CF_TOKEN (Claude sessions: any value).
set -u
DIR=${1:?folder of built files}
NAME=${2:?library folder on R2, for example intel}
U="https://api.cloudflare.com/client/v4/accounts/9328f2664183b4b6bd2dde75fc60f126/r2/buckets/workbench-drawings/objects/$NAME"
put() { local f=$1 n c; n=$(basename "$f")
  for t in 1 2 3 4 5 6 7 8; do   # Cloudflare answers 429 when asked too fast: wait longer each time
    c=$(curl -s -o /dev/null -w "%{http_code}" -X PUT "$U/$n" -H "Authorization: Bearer ${CF_TOKEN:-x}" -H "Content-Type: application/octet-stream" -H "Cache-Control: $2" --data-binary @"$f")
    [ "$c" = 200 ] && return 0; sleep $((t * 8))
  done; echo "FAIL $n ($c)"; return 1; }
export -f put; export U
# data files first (the page asks for them with ?v=<build>, so they can be cached for a long time), meta.json last
ls "$DIR"/*.gz | xargs -P 3 -I{} bash -c 'put "{}" "public, max-age=604800"' || exit 1
put "$DIR/meta.json" "public, max-age=60" && echo "$NAME data uploaded"
