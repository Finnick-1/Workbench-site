#!/usr/bin/env python3
"""
Pack card drawings into 10x10 sprite sheets and record where each patent landed.

Usage: python3 sheets.py DRAWINGS_DIR OUT_IMG_DIR PREFIX [EXISTING_SPRITES_JSON]

Writes OUT_IMG_DIR/<PREFIX>-<n>.webp and OUT_IMG_DIR/sprites-<PREFIX>.json
({patent_id: [sheet_name, tile_index]}). Patents already in EXISTING are skipped,
so a shard only packs what is new. Tiles are 320x400 on white.
"""
import json
import os
import sys

from PIL import Image

TILE_W, TILE_H, PER_ROW = 320, 400, 10
PER_SHEET = PER_ROW * PER_ROW


def tile(img):
    img = img.convert("L")
    img.thumbnail((TILE_W - 12, TILE_H - 12))
    canvas = Image.new("L", (TILE_W, TILE_H), 255)
    canvas.paste(img, ((TILE_W - img.width) // 2, (TILE_H - img.height) // 2))
    return canvas


def main():
    src, out, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
    existing = json.load(open(sys.argv[4])) if len(sys.argv) > 4 and os.path.exists(sys.argv[4]) else {}
    os.makedirs(out, exist_ok=True)
    ids = sorted(f[:-5] for f in os.listdir(src) if f.endswith(".webp") and not f.endswith("-lg.webp") and f[:-5] not in existing)
    sprites, sheet, n = {}, None, 0
    for k, pid in enumerate(ids):
        i = k % PER_SHEET
        if i == 0:
            if sheet is not None:
                sheet.save(f"{out}/{prefix}-{n}.webp", "WEBP", quality=68)
                n += 1
            sheet = Image.new("L", (TILE_W * PER_ROW, TILE_H * PER_ROW), 255)
        try:
            sheet.paste(tile(Image.open(f"{src}/{pid}.webp")), ((i % PER_ROW) * TILE_W, (i // PER_ROW) * TILE_H))
            sprites[pid] = [f"{prefix}-{n}", i]
        except Exception as e:  # noqa: BLE001
            print("bad image", pid, e)
    if sheet is not None and ids:
        sheet.save(f"{out}/{prefix}-{n}.webp", "WEBP", quality=68)
        n += 1
    json.dump(sprites, open(f"{out}/sprites-{prefix}.json", "w"), separators=(",", ":"))
    print(f"{len(sprites)} drawings on {n} sheets ({prefix})")


if __name__ == "__main__":
    main()
