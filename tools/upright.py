#!/usr/bin/env python3
"""
UPRIGHT: list card drawings that are probably lying on their side.

Tesseract's orientation detector reads the lettering on the sheet ("FIG. 1",
the reference numbers). It tells left-turned from right-turned well, but on
a sparse drawing it cannot tell upright from upside down, so this tool does
NOT rotate anything: it writes the suspects to SUSPECTS_FILE and drawings.py
fetches those sheets again (FORCE=1) and decides from the page header, which
has a full line of text. Patents already checked are listed in DONE_FILE so
a rerun only looks at new cards.

Usage: python3 upright.py DRAWINGS_DIR DONE_FILE SUSPECTS_FILE [WORKERS]
"""
import io
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image


def osd(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = subprocess.run(["tesseract", "stdin", "-", "--psm", "0"], input=buf.getvalue(), capture_output=True)
    m = re.search(rb"Rotate: (\d+).*?Orientation confidence: ([\d.]+)", r.stdout, re.S)
    return (int(m.group(1)), float(m.group(2))) if m else (None, 0.0)


def suspect(path):
    """True when the lettering seems to run up or down the card."""
    img = Image.open(path).convert("L")
    rot, c = osd(img)
    if rot not in (90, 270) or c < 0.2:
        return False
    big = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    rot, c = osd(big)
    return rot in (90, 270) and c >= 0.3


def fix(pid, drw):
    try:
        return pid, "turned" if suspect(f"{drw}/{pid}.webp") else "ok"
    except Exception as e:  # noqa: BLE001
        return pid, f"error {type(e).__name__}"


def main():
    drw, done_file, rotated_file = sys.argv[1:4]
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    done = set(open(done_file).read().split()) if os.path.exists(done_file) else set()
    ids = sorted(f[:-5] for f in os.listdir(drw) if f.endswith(".webp") and not f.endswith("-lg.webp") and f[:-5] not in done)
    print(f"{len(ids)} cards to check ({len(done)} already done)", flush=True)
    n = turned = 0
    with open(done_file, "a") as df, open(rotated_file, "a") as rf, ThreadPoolExecutor(workers) as ex:
        for pid, note in ex.map(lambda p: fix(p, drw), ids):
            n += 1
            df.write(pid + "\n")
            if note.startswith("turned"):
                turned += 1
                rf.write(pid + "\n")
                rf.flush()
            if n % 1000 == 0:
                df.flush()
                print(f"  {n} checked, {turned} suspects", flush=True)
    print(f"done: {n} checked, {turned} suspects")


if __name__ == "__main__":
    main()
