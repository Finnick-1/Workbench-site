#!/usr/bin/env bash
# The whole weekly site update in one go (run from the repository root, on a claude/* branch):
#   1. list catalog patents that have no drawing yet
#   2. fetch their first drawing sheet from the USPTO (works from Claude's machine; GitHub runners get 403)
#   3. pack the drawings into sprite sheets and add them to img/sprites.json
#   4. upload the sheets to Cloudflare R2 (they are not kept in this repo)
#   5. rebuild the data files and the page
# Nothing here calls an AI model, so it costs nothing. Safe to run again: finished work is skipped.
# Needs: python3 with pymupdf pillow scipy numpy; a Cloudflare token for upload_r2.sh (see that file).
# WORK=/path keeps downloaded drawings between runs (default /tmp/wb-weekly).
set -euo pipefail
WORK=${WORK:-/tmp/wb-weekly}
mkdir -p "$WORK/drw"
python3 tools/todo_ids.py 1 0 img > "$WORK/all.txt"
# Patents the USPTO withdrew after grant, and the few whose PDF the USPTO cannot build, never get a drawing: skip them.
python3 - "$WORK/all.txt" > "$WORK/ids.txt" <<'PY'
import json, sys
skip = set(json.load(open("tools/withdrawn.json"))) | set(json.load(open("tools/nopdf.json")))
print("\n".join(i for i in (l.strip() for l in open(sys.argv[1])) if i and i not in skip))
PY
n=$(grep -c . "$WORK/ids.txt" || true)
echo "weekly: $n patents need a drawing"
if [ "$n" -gt 0 ]; then
  NO_HERO=1 python3 tools/drawings.py "$WORK/ids.txt" "$WORK/drw" "${WORKERS:-6}" | tail -n 3
  prefix="w$(date -u +%m%d%H%M)"            # the time is in the name so a second run never overwrites a sheet
  python3 tools/sheets.py "$WORK/drw" img "$prefix" img/sprites.json
  python3 - "$prefix" "$WORK/drw" <<'PY'
import json, os, sys
prefix, drw = sys.argv[1], sys.argv[2]
sprites = json.load(open("img/sprites.json"))
new = json.load(open(f"img/sprites-{prefix}.json"))
none = set(json.load(open("img/no-drawing.json"))) | {f[:-5] for f in os.listdir(drw) if f.endswith(".none")}
sprites.update(new)
none -= set(sprites)
json.dump(sprites, open("img/sprites.json", "w"), separators=(",", ":"))
json.dump(sorted(none), open("img/no-drawing.json", "w"))
os.remove(f"img/sprites-{prefix}.json")
print(f"weekly: added {len(new)} drawings; {len(sprites)} total, {len(none)} without one")
PY
  bash tools/upload_r2.sh
fi
bash tools/build.sh
echo "weekly: done. Commit, push this branch and open a pull request for Silas to merge."
