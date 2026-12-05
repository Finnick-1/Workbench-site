#!/usr/bin/env python3
"""
Every drawing sheet of a patent, for the "Drawings tour" on its page.

For each id: download the USPTO PDF, find the run of drawing pages (same ink
test as drawings.py), stand sideways sheets up, render each at SHEET_W px,
read the "FIG. n" labels with tesseract, and write

  OUT/s/<id>/<n>.webp     the sheets, n = 1, 2, ...
  OUT/s/<id>.json         {"sheets": [{"n": 1, "figs": ["1", "2"], "w": .., "h": ..}], "pages": <pdf pages>}

Usage: sheets_tour.py ID_LIST OUT_DIR [WORKERS] [PDF_CACHE_DIR]
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import pymupdf
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drawings  # noqa: E402  (fetch, ink_shape, sideways, trim)

SHEET_W = 1000
MAX_SHEETS = 14
FIG = re.compile(r"F\s?I\s?G\s?(?:URE|S)?\s*\.?\s*(\d{1,2}\s?[A-Za-z]?)\b", re.I)


def is_drawing(page):
    largest, n = drawings.ink_shape(page)
    return largest >= 0.12 or (largest >= 0.04 and n < 250)


def drawing_pages(doc):
    first = drawings.first_drawing_page(doc)
    if first is None:
        return []
    pages = [first]
    for i in range(first + 1, min(len(doc), first + 40)):
        if is_drawing(doc[i]):
            pages.append(i)
        elif len(pages) >= 1 and i > first + 1:
            break                                   # the description has started
        if len(pages) >= MAX_SHEETS:
            break
    return pages


def fig_labels(img):
    """FIG numbers printed on a sheet, by OCR of a reduced copy."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        small = img.copy()
        small.thumbnail((1100, 1500))
        small.save(f.name)
        try:
            txt = subprocess.run(["timeout", "40", "tesseract", f.name, "-", "--psm", "11"], capture_output=True, text=True,
                                 env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
        except Exception:  # noqa: BLE001
            txt = ""
        finally:
            os.unlink(f.name)
    figs = []
    for m in FIG.finditer(txt):
        label = m.group(1).replace(" ", "").upper()
        if label not in figs:
            figs.append(label)
    return figs[:12]


def save_sheet(img, path):
    """Line art is stored as crisp two-level lossless webp (about 12 KB); sheets with
    photographs or shading keep their grays as lossy webp."""
    img = img.convert("L")
    img.thumbnail((900, 1400))
    hist = img.histogram()
    mid = sum(hist[60:190]) / max(1, img.width * img.height)
    if mid > 0.08:
        img.save(path, "WEBP", quality=45, method=4)
    else:
        img.point(lambda v: 255 if v > 170 else 0).save(path, "WEBP", lossless=True, quality=100, method=4)


def process(pid, out, cache):
    dest = os.path.join(out, "s", f"{pid}.json")
    if os.path.exists(dest):
        return "skip"
    pdf_path = os.path.join(cache, f"{pid}.pdf") if cache else None
    if pdf_path and os.path.exists(pdf_path):
        data = open(pdf_path, "rb").read()
    else:
        data = drawings.fetch(pid)
        if pdf_path:
            open(pdf_path, "wb").write(data)
    doc = pymupdf.open(stream=io.BytesIO(data), filetype="pdf")
    pages = drawing_pages(doc)
    folder = os.path.join(out, "s", pid)
    os.makedirs(folder, exist_ok=True)
    sheets = []
    for n, pno in enumerate(pages, 1):
        img = drawings.render(doc, pno, SHEET_W)
        turn = drawings.sideways(img)
        if turn:
            img = img.rotate(-turn, expand=True)
        img = drawings.trim(img)
        save_sheet(img, os.path.join(folder, f"{n}.webp"))
        sheets.append({"n": n, "figs": fig_labels(img), "w": img.width, "h": img.height})
    total = doc.page_count
    doc.close()
    json.dump({"sheets": sheets, "pages": total}, open(dest, "w"), separators=(",", ":"))
    return f"{len(sheets)} sheets"


def main():
    ids_file, out = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    cache = sys.argv[4] if len(sys.argv) > 4 else None
    os.makedirs(os.path.join(out, "s"), exist_ok=True)
    ids = [l.strip() for l in open(ids_file) if l.strip() and not l.startswith("#")]
    done = [0]

    def one(pid):
        t = time.time()
        try:
            r = process(pid, out, cache)
            print(f"ok   {pid} {r} {time.time() - t:.0f}s", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {pid} {type(e).__name__}: {str(e)[:80]}", flush=True)
        done[0] += 1
        if done[0] % 50 == 0:
            print(f"progress: {done[0]}/{len(ids)}", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, ids))
    print("done")


if __name__ == "__main__":
    main()
