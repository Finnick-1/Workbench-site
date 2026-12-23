#!/usr/bin/env python3
"""
STACKS FIGURES: the first figure of each open-access paper, as a card picture.

For every paper that has its plain-English page, a PMC id and a licence that allows reuse with credit
(CC BY, CC0, CC BY-SA), find the paper's files in NCBI's PMC open-access dataset (a public AWS bucket), download the
first figure, and fit it on a white 320x400 tile (the same tile patents use). Tiles are packed 10x10 into
sheets f<n>.webp; tools/stacks_figs.json maps paper id -> ["stacks/f<n>", slot].

Usage: python3 tools/paper_figs.py WORK_DIR [LIMIT]     (resumable: WORK_DIR keeps tiles and a done-list)
Then:  python3 tools/paper_figs.py WORK_DIR pack OUT_DIR
"""
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
S3 = "https://pmc-oa-opendata.s3.amazonaws.com"      # NCBI's PMC open-access dataset (public, on AWS Open Data)
DB = "https://evugdkbncakmgxcssptv.supabase.co/rest/v1/papers"
KEY = "sb_publishable_eXUfR3j5lLrF7aNfXf-3jg_ZjyDL1H3"
OK_LICENCE = {"cc by", "cc0", "cc by-sa"}          # reuse with credit is allowed; NC and ND licences are left out
TILE_W, TILE_H, PER_ROW = 320, 400, 10
MAP = os.path.join(HERE, "stacks_figs.json")
IMG = re.compile(r"\.(jpe?g|png|webp|gif|tiff?)$", re.I)
FIRST = re.compile(r"(?:^|[^a-z0-9])(?:g|gr|fig|figure|f|img|image)[-_ ]?0*1(?:[^0-9]|$)", re.I)


def todo():
    rows, last = [], ""
    while True:
        url = f"{DB}?select=id,pmcid,license&plain_points=not.is.null&pmcid=not.is.null&order=id&limit=1000" + (f"&id=gt.{last}" if last else "")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"apikey": KEY}), timeout=120) as r:
            batch = json.loads(r.read())
        rows += batch
        if len(batch) < 1000:
            return [r for r in rows if (r.get("license") or "").lower() in OK_LICENCE]
        last = batch[-1]["id"]


def natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def pick(keys):
    """keys: [(name, size)] of one article's files. The likeliest first figure, best guess first."""
    names = [n for n, size in keys if IMG.search(n) and size > 6000]
    stems = {os.path.splitext(n)[0] for n in names if not n.lower().endswith(".gif")}
    names = [n for n in names if not (n.lower().endswith(".gif") and os.path.splitext(n)[0] in stems)]   # gifs are thumbnails
    names.sort(key=lambda n: (not FIRST.search(os.path.basename(n)), natural(os.path.basename(n))))
    return names[:3]


def tile(img):
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    img = img.convert("RGB")
    img.thumbnail((TILE_W - 12, TILE_H - 12), Image.LANCZOS)
    canvas = Image.new("RGB", (TILE_W, TILE_H), (255, 255, 255))
    canvas.paste(img, ((TILE_W - img.width) // 2, (TILE_H - img.height) // 2))
    return canvas


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "stacks-figures/1.0"}), timeout=60) as r:
        return r.read()


def fetch(p, work):
    out = f"{work}/tiles/{p['id']}.jpg"
    try:
        listing = get(f"{S3}/?list-type=2&prefix={p['pmcid']}.&max-keys=400").decode("utf-8", "replace")
        keys = [(html.unescape(k), int(n)) for k, n in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", listing, flags=re.S)]
        if not keys:
            return p["id"], "none"
        latest = max({k.split("/")[0] for k, _ in keys}, key=lambda d: int(d.rsplit(".", 1)[1]) if d.rsplit(".", 1)[-1].isdigit() else 0)
        for name in pick([(k, n) for k, n in keys if k.startswith(latest + "/")]):
            try:
                img = Image.open(io.BytesIO(get(f"{S3}/{urllib.parse.quote(name)}")))
                img.load()
            except Exception:  # noqa: BLE001
                continue
            if img.width >= 200 and img.height >= 150 and 0.25 <= img.width / img.height <= 4:
                tile(img).save(out, "JPEG", quality=88)
                return p["id"], "ok"
        return p["id"], "none"
    except urllib.error.HTTPError as e:
        return p["id"], "none" if e.code == 404 else None      # None: try again next time
    except Exception:  # noqa: BLE001
        return p["id"], None


def collect(work, limit):
    os.makedirs(f"{work}/tiles", exist_ok=True)
    done_path = f"{work}/done.json"
    done = json.load(open(done_path)) if os.path.exists(done_path) else {}
    papers = [p for p in todo() if p["id"] not in done][:limit]
    print(f"{len(papers)} papers to fetch ({len(done)} already tried)", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=12) as pool:
        for i, (pid, res) in enumerate(pool.map(lambda p: fetch(p, work), papers), 1):
            if res:
                done[pid] = res
            if i % 200 == 0:
                json.dump(done, open(done_path, "w"))
                print(f"  {i} tried, {sum(1 for v in done.values() if v == 'ok')} figures, {time.time() - t0:.0f}s", flush=True)
    json.dump(done, open(done_path, "w"))
    c = lambda k: sum(1 for v in done.values() if v == k)
    print(f"figures {c('ok')}, no figure {c('none')}")


def pack(work, out):
    """Append new tiles to the sheets. Slots never move, so finished sheets never change."""
    os.makedirs(out, exist_ok=True)
    fmap = json.load(open(MAP)) if os.path.exists(MAP) else {}
    new = sorted(f[:-4] for f in os.listdir(f"{work}/tiles") if f.endswith(".jpg") and f[:-4] not in fmap)
    slot = len(fmap)
    touched = set()
    for pid in new:
        fmap[pid] = [f"stacks/f{slot // 100}", slot % 100]
        touched.add(slot // 100)
        slot += 1
    by_sheet = {}
    for pid, (name, i) in fmap.items():
        n = int(name.rsplit("f", 1)[1])
        if n in touched:
            by_sheet.setdefault(n, []).append((i, pid))
    for n, items in sorted(by_sheet.items()):
        sheet = Image.new("RGB", (TILE_W * PER_ROW, TILE_H * PER_ROW), (255, 255, 255))
        for i, pid in items:
            sheet.paste(Image.open(f"{work}/tiles/{pid}.jpg"), ((i % PER_ROW) * TILE_W, (i // PER_ROW) * TILE_H))
        sheet.save(f"{out}/f{n}.webp", "WEBP", quality=72, method=4)
    json.dump(fmap, open(MAP, "w"), separators=(",", ":"))
    print(f"{len(new)} new figures, {len(fmap)} in all, {len(by_sheet)} sheets written")


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[2] == "pack":
        pack(sys.argv[1], sys.argv[3])
    else:
        collect(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10 ** 9)
