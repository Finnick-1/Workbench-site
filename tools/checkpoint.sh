#!/usr/bin/env bash
# Pack new cards into sheets, rebuild the site data, commit and push.
# Usage: checkpoint.sh SITE_REPO DRAWINGS_DIR [PRUNE_IDS_FILE]
# Ids listed in PRUNE_IDS_FILE are dropped from the sprite map first, so re-cut cards get repacked.
set -u
SITE=$1; DRW=$2; PRUNE=${3:-}
cd "$SITE" || exit 1
log() { echo "$(date -u +%H:%M:%S) $*"; }
git fetch -q origin main && git merge -q --no-edit origin/main 2>/dev/null
if [ -n "$PRUNE" ] && [ -s "$PRUNE" ]; then
  python3 - "$PRUNE" <<'PY'
import json, sys
sp = json.load(open("img/sprites.json")); n = 0
for i in open(sys.argv[1]).read().split():
    n += sp.pop(i, None) is not None
json.dump(sp, open("img/sprites.json", "w"), separators=(",", ":")); print(f"pruned {n} from the sprite map")
PY
fi
tag="l$(date -u +%m%d%H%M)"
python3 tools/sheets.py "$DRW" /tmp/ck_out "$tag" img/sprites.json | tail -n 1
python3 - "$DRW" <<'PY'
import glob, json, os, shutil, sys
drw = sys.argv[1]
sprites = json.load(open("img/sprites.json")) if os.path.exists("img/sprites.json") else {}
none = set(json.load(open("img/no-drawing.json"))) if os.path.exists("img/no-drawing.json") else set()
for f in glob.glob("/tmp/ck_out/sprites-*.json"):
    sprites.update(json.load(open(f)))
none |= {os.path.basename(f)[:-5] for f in glob.glob(f"{drw}/*.none")}
for f in glob.glob("/tmp/ck_out/*.webp"):
    shutil.move(f, "img/" + os.path.basename(f))
json.dump(sprites, open("img/sprites.json", "w"), separators=(",", ":"))
json.dump(sorted(none), open("img/no-drawing.json", "w"))
print(f"sprite map: {len(sprites)} drawings, {len(none)} without")
PY
rm -rf /tmp/ck_out
bash tools/build.sh | tail -n 1
git add -A
if git diff --cached --quiet; then log "checkpoint: nothing new"; exit 0; fi
git -c user.name="workbench-bot" -c user.email="workbench-bot@users.noreply.github.com" commit -qm "Drawings $(date -u +%F\ %H:%M)"
for i in 1 2 3; do git -c push.negotiate=true push -q && { log "checkpoint pushed"; exit 0; }; git fetch -q origin main; git rebase -q origin/main || git rebase --abort; sleep 20; done
log "checkpoint push FAILED"
