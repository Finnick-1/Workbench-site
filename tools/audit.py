#!/usr/bin/env python3
"""
PASS 1 QUALITY AUDIT (free, no AI)
Checks every patent's text and drawing and writes a report plus fix lists.

Usage: python3 audit.py CATALOG.json DRAWINGS_DIR OUT_DIR

Text checks (from the catalog):
  no_summary        plain_summary missing
  short_summary     under 2 sentences / 120 characters
  title_echo        plain_title is just the official title (or 70% of its words)
  long_title        plain_title over 8 words
  jargon_title      plain_title keeps words like "apparatus", "method", "system thereof"
  few_points        fewer than 4 bullets
  unled_points      bullets without a "Lead words:" opener
  dup_points        two bullets that say the same thing
Drawing checks (from the card images):
  no_card           no drawing file although the patent is not in the no-drawing list
  blank_card        almost no ink (bad page pick or empty sheet)
  text_card         looks like a text page (thousands of small marks, no big shape)
  sideways_card     much wider than tall: a landscape sheet, probably rotated
Outputs: OUT_DIR/report.json (counts + ids per check), OUT_DIR/rewrite.txt (ids for the AI pass),
         OUT_DIR/redraw.txt (ids whose drawing should be re-cut), OUT_DIR/rotate.txt
"""
import collections
import json
import os
import re
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

JARGON = re.compile(r"\b(apparatus|method|methods|thereof|therefor|system and method|composition|assembly)\b", re.I)


def words(s):
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


def text_checks(p):
    bad = []
    s, t, ot, pts = p.get("plain_summary") or "", p.get("plain_title") or "", p.get("title") or "", p.get("plain_points") or []
    if not s:
        bad.append("no_summary")
    elif len(s) < 120 or len(re.findall(r"[.!?](\s|$)", s)) < 2:
        bad.append("short_summary")
    if t:
        tw, ow = words(t), words(ot)
        if t.strip().lower() == ot.strip().lower() or (tw and len(tw & ow) / len(tw) >= 0.7 and len(tw) >= 4):
            bad.append("title_echo")
        if len(t.split()) > 8:
            bad.append("long_title")
        if JARGON.search(t):
            bad.append("jargon_title")
    if s and len(pts) < 4:
        bad.append("few_points")
    if pts and sum(1 for x in pts if not re.match(r"^[^:]{2,40}:\s", x)) > 1:
        bad.append("unled_points")
    if len(pts) >= 2:
        sets = [words(re.sub(r"^[^:]*:", "", x)) for x in pts]
        for i in range(len(sets)):
            for j in range(i + 1, len(sets)):
                if sets[i] and sets[j] and len(sets[i] & sets[j]) / min(len(sets[i]), len(sets[j])) > 0.75:
                    bad.append("dup_points")
                    break
            else:
                continue
            break
    return bad


def drawing_checks(path):
    img = Image.open(path).convert("L")
    a = np.asarray(img)
    ink = (a < 160)
    frac = ink.mean()
    bad = []
    if frac < 0.0012:                      # thin-line drawings sit near 0.003 and are fine
        bad.append("blank_card")
    else:
        small = ndimage.binary_dilation(ink[::2, ::2], iterations=1)
        lab, n = ndimage.label(small, structure=np.ones((3, 3)))
        if n:
            largest = max((s[0].stop - s[0].start) * (s[1].stop - s[1].start) for s in ndimage.find_objects(lab)) / small.size
            if n > 1500 and largest < 0.08:
                bad.append("text_card")
    if img.width > img.height * 1.4:
        bad.append("sideways_card")
    return bad


def main():
    catalog, drw, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    data = json.load(open(catalog))
    rows = data["patents"] if isinstance(data, dict) else data
    none = set()
    for cand in (os.path.join(os.path.dirname(drw), "img", "no-drawing.json"), "img/no-drawing.json"):
        if os.path.exists(cand):
            none |= set(json.load(open(cand)))
    hits = collections.defaultdict(list)
    for i, p in enumerate(rows):
        for b in text_checks(p):
            hits[b].append(p["id"])
        card = f"{drw}/{p['id']}.webp"
        if os.path.exists(card):
            try:
                for b in drawing_checks(card):
                    hits[b].append(p["id"])
            except Exception:  # noqa: BLE001
                hits["unreadable_card"].append(p["id"])
        elif p["id"] not in none and not os.path.exists(f"{drw}/{p['id']}.none"):
            hits["no_card"].append(p["id"])
        if i % 5000 == 0 and i:
            print(f"  {i} checked", flush=True)
    report = {"patents": len(rows), "counts": {k: len(v) for k, v in sorted(hits.items())}, "ids": dict(hits)}
    json.dump(report, open(f"{out}/report.json", "w"))
    rewrite = sorted(set(sum((hits[k] for k in ("no_summary", "short_summary", "title_echo", "long_title", "jargon_title", "few_points", "unled_points", "dup_points")), [])))
    redraw = sorted(set(hits["blank_card"] + hits["text_card"] + hits["no_card"]))
    open(f"{out}/rewrite.txt", "w").write("\n".join(rewrite))
    open(f"{out}/redraw.txt", "w").write("\n".join(redraw))
    open(f"{out}/rotate.txt", "w").write("\n".join(hits["sideways_card"]))
    print(json.dumps(report["counts"], indent=1))
    print(f"{len(rewrite)} to rewrite, {len(redraw)} to redraw, {len(hits['sideways_card'])} to rotate")


if __name__ == "__main__":
    main()
