#!/usr/bin/env python3
"""
DRAWINGS: fetch each patent's official PDF from the USPTO and cut out
  1. a card image   (the first drawing sheet, trimmed to the drawing)
  2. a hero image   (same sheet at higher resolution)

Usage:
  python3 drawings.py IDS.txt OUT_DIR [WORKERS]

IDS.txt has one patent number per line. Writes OUT_DIR/<id>.webp (card) and
OUT_DIR/<id>-lg.webp (hero), skipping ids already done. Prints one line per
patent. Public-domain source: image-ppubs.uspto.gov. FORCE=1 redoes ids that
already have files (used to re-cut sheets found lying on their side).
"""
import concurrent.futures
import io
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

import numpy as np
import pymupdf
from PIL import Image, ImageOps
from scipy import ndimage

PDF_URL = "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}"
CARD_W, HERO_W = 480, 1200


import urllib.error

THROTTLE_UNTIL = [0.0]          # when the USPTO says 403/429, every worker pauses until this time


def fetch(pid):
    req = urllib.request.Request(PDF_URL.format(pid), headers={"User-Agent": "Mozilla/5.0 (compatible; Workbench patent browser)"})
    for attempt in range(4):
        wait = THROTTLE_UNTIL[0] - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            e.close()                                     # otherwise each refused request leaks a file handle
            if e.code in (403, 429, 503) and attempt < 3:
                THROTTLE_UNTIL[0] = max(THROTTLE_UNTIL[0], time.time() + 90 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise


def ink_shape(page):
    """(largest connected shape as a fraction of the page, number of shapes)
    at 50 dpi, after thickening the ink so thin pencil lines join up."""
    z = 50 / 72
    pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    h, w = a.shape
    body = a[int(h * .08):int(h * .96), int(w * .05):int(w * .95)] < 200
    body = ndimage.binary_dilation(body, iterations=2)
    lab, n = ndimage.label(body, structure=np.ones((3, 3)))
    if n == 0:
        return 0.0, 0
    largest = max((s[0].stop - s[0].start) * (s[1].stop - s[1].start)
                  for s in ndimage.find_objects(lab)) / body.size
    return largest, n


def first_drawing_page(doc):
    """USPTO PDFs are scans with no text layer, so look at the ink instead:
    a drawing sheet has one big connected shape; a text page has only
    small ones (words and lines). Modern patents put drawings after the
    front matter; before the 1970s the drawing IS page one. Returns None
    when no page looks like a drawing (text-only patents)."""
    for i in range(1, min(len(doc), 20)):
        largest, n = ink_shape(doc[i])
        if largest >= 0.12 or (largest >= 0.04 and n < 250):
            return i
    largest, n = ink_shape(doc[0])
    if largest >= 0.04 and n < 250:
        return 0
    return None


def trim(img, pad=24):
    """Cut the white margins, keep a little air, and square-ish the result."""
    g = ImageOps.autocontrast(img.convert("L"))
    bw = g.point(lambda v: 0 if v < 200 else 255)
    bbox = ImageOps.invert(bw).getbbox()
    if bbox:
        l, t, r, b = bbox
        # drop the header line ("U.S. Patent  Jun. 4, 2024  Sheet 1 of 65") when it sits on top
        h = b - t
        if h > 300:
            t = t + int(h * 0.06)
            bbox2 = ImageOps.invert(bw.crop((l, t, r, b))).getbbox()
            if bbox2:
                l, t, r, b = l + bbox2[0], t + bbox2[1], l + bbox2[2], t + bbox2[3]
        img = img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad)))
    return img


def sideways(img):
    """Degrees clockwise the sheet should turn so its lettering reads upright, or 0.
    The USPTO turns wide sheets either way, so the page header cannot tell us; the
    figure's own lettering can. Tesseract's orientation detector votes at several
    sizes; we turn only when the votes agree and are confident, because a wrong
    turn is worse than a sideways sheet. Does nothing when Tesseract is missing."""
    if not shutil.which("tesseract"):
        return 0
    def osd(im):
        buf = io.BytesIO()
        im.save(buf, "PNG")
        r = subprocess.run(["tesseract", "stdin", "-", "--psm", "0"], input=buf.getvalue(), capture_output=True)
        m = re.search(rb"Rotate: (\d+).*?Orientation confidence: ([\d.]+)", r.stdout, re.S)
        return (int(m.group(1)), float(m.group(2))) if m else (None, 0.0)
    base = img.copy()
    base.thumbnail((700, 1000))
    tally = {}
    for z in (1.5, 2.0, 1.0, 3.0):
        im = base.resize((int(base.width * z), int(base.height * z)), Image.LANCZOS) if z != 1 else base
        rot, c = osd(im)
        if rot is not None:
            tally[rot] = tally.get(rot, 0) + c
        total = sum(tally.values())
        if z == 2.0 and total >= 3 and max(tally.values()) >= 0.9 * total and max(tally, key=tally.get) == 0:
            return 0                                          # clearly upright already: save two calls
    if not tally:
        return 0
    rot = max(tally, key=tally.get)
    total = sum(tally.values())
    return rot if rot in (90, 270) and tally[rot] >= 0.7 * total and total >= 3.0 else 0


def render(doc, page_no, width):
    page = doc[page_no]
    zoom = width / page.rect.width
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def process(pid, out):
    card, hero = f"{out}/{pid}.webp", f"{out}/{pid}-lg.webp"
    if not os.environ.get("FORCE") and ((os.path.exists(card) and os.path.exists(hero)) or os.path.exists(f"{out}/{pid}.none")):
        return pid, "skip", 0
    t0 = time.time()
    data = fetch(pid)
    doc = pymupdf.open(stream=data, filetype="pdf")
    n = first_drawing_page(doc)
    if n is None:
        pages = len(doc)
        doc.close()
        open(f"{out}/{pid}.none", "w").close()
        return pid, f"no drawing in {pages} pages", time.time() - t0
    big = trim(render(doc, n, HERO_W))
    turn = sideways(big)                             # sheets scanned sideways: stand them up
    if turn:
        big = big.rotate(-turn, expand=True)
    big.save(hero, "WEBP", quality=72)
    small = big.copy()
    small.thumbnail((CARD_W, CARD_W * 2))
    small.save(card, "WEBP", quality=70)
    pages = len(doc)
    doc.close()
    with open(f"{out}/{pid}.page", "w") as f:
        f.write(str(n + 1))
    return pid, f"page {n + 1}/{pages} {len(data) // 1024}KB", time.time() - t0


def main():
    ids = [l.strip() for l in open(sys.argv[1]) if l.strip()]
    out = sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    os.makedirs(out, exist_ok=True)
    done = fail = 0
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(process, pid, out): pid for pid in ids}
        for f in concurrent.futures.as_completed(futs):
            pid = futs[f]
            try:
                pid, note, dt = f.result()
                done += 1
                print(f"ok   {pid} {note} {dt:.1f}s", flush=True)
            except Exception as e:  # noqa: BLE001
                fail += 1
                print(f"FAIL {pid} {type(e).__name__}: {str(e)[:80]}", flush=True)
    print(f"done {done} failed {fail}")


if __name__ == "__main__":
    main()
