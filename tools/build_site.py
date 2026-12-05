#!/usr/bin/env python3
"""
BUILD THE BROWSING APP'S DATA

Reads the patent catalog (a JSON dump of the Supabase `patents` table plus
famous.json), the drawings folder, and writes app/site/:

  site/data/meta.json         careers, fields, counts, famous list, on-this-day index
  site/data/patents.json      one compact row per patent, for the grid and search
  site/data/detail-<n>.json   abstracts, inventors, codes and related patents, in chunks
  site/img/s<n>.webp          sprite sheets: 5x5 tiles of 400x500 card drawings

Usage: python3 build_site.py PATENTS_DUMP.json DRAWINGS_DIR [OUT_DIR]
"""
import collections
import datetime
import gzip
import json
import math
import os
import re
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                         # careers.py and settings.py sit beside this file here
from careers import CAREERS            # noqa: E402  (the repo's career map)
import settings                        # noqa: E402

# Sprite layout. The Claude artifact (at most 511 files) uses 5x5 sheets of 400x500 tiles;
# the website uses 10x10 sheets of 320x400 tiles: set SHEET=10 in the environment.
PER_ROW = int(os.environ.get("SHEET", "5"))
TILE_W, TILE_H = (320, 400) if PER_ROW >= 10 else (400, 500)
PER_SHEET = PER_ROW * PER_ROW
DETAIL_CHUNK = 400
RELATED = 8

FIELD_OF_CAREER_GROUP = {}


def load_catalog(dump, famous_path):
    data = json.load(open(dump))
    rows, stories = (data["patents"], data.get("stories", [])) if isinstance(data, dict) else (data, [])
    famous = json.load(open(famous_path))
    by_id = {r["id"]: r for r in rows}
    for f in famous:
        r = by_id.get(f["id"]) or {"id": f["id"], "cpc_codes": [], "field": "famous", "assignee": None}
        r.update({"title": f["title"], "grant_date": f["date"], "inventors": [f["inventor"]],
                  "careers_ai": f["careers"], "famous": True,
                  "kind": "design" if f["id"].startswith("D") else "utility"})
        r["plain_summary"] = r.get("plain_summary") or f["blurb"]    # the investigator's text wins over the blurb
        by_id[r["id"]] = r
    return list(by_id.values()), stories


def tokens(p):
    t = set()
    for code in p.get("cpc_codes") or []:
        code = code.replace(" ", "")
        t.add("c:" + code)
        t.add("g:" + code.split("/")[0])
    return t


def related(patents):
    """Same idea as export_site.related(): share rare classification codes.
    Famous patents have no codes, so they link by career instead."""
    toks = {p["id"]: tokens(p) for p in patents}
    for p in patents:
        for c in p["careers"]:
            toks[p["id"]].add("k:" + c)
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(patents)
    weight = {t: math.log(n / len(ids)) * (2.0 if t[0] == "c" else 0.4 if t[0] == "k" else 1.0)
              for t, ids in index.items() if 1 < len(ids) <= 600}
    out = {}
    for pid, ts in toks.items():
        score = collections.Counter()
        for t in ts:
            w = weight.get(t)
            if w:
                for other in index[t]:
                    if other != pid:
                        score[other] += w
        out[pid] = [o for o, _ in score.most_common(RELATED)]
    return out


def tile(img):
    """Fit a drawing into a white 400x500 tile."""
    img = img.convert("L")
    img.thumbnail((TILE_W - 16, TILE_H - 16))
    canvas = Image.new("L", (TILE_W, TILE_H), 255)
    canvas.paste(img, ((TILE_W - img.width) // 2, (TILE_H - img.height) // 2))
    return canvas


def main():
    dump, drawings = sys.argv[1], sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(HERE)
    os.makedirs(f"{out}/data", exist_ok=True)
    os.makedirs(f"{out}/img", exist_ok=True)

    patents, stories = load_catalog(dump, os.path.join(HERE, "famous.json"))
    story_of = {s["patent_id"]: s for s in stories}
    for p in patents:
        p["careers"] = [c for c in (p.get("careers_ai") or p.get("careers_cpc") or []) if c in CAREERS]
        p["has_drawing"] = os.path.exists(f"{drawings}/{p['id']}.webp")
        p["kind"] = p.get("kind") or ("design" if p["id"].startswith("D") else "reissue" if p["id"].startswith("RE") else "utility")

    # Order: famous first, then by field so a career's drawings share sprite sheets, then score.
    patents.sort(key=lambda p: (not p.get("famous"), p.get("field") or "", -(p.get("fun_score") or p.get("triage_score") or 0), p["id"]))

    sprite_map = json.load(open(os.environ["SPRITES"])) if os.environ.get("SPRITES") else None
    if sprite_map is not None:                       # sheets were packed elsewhere (tools/sheets.py)
        for p in patents:
            p["sprite"] = sprite_map.get(p["id"])
            p["has_drawing"] = p["sprite"] is not None
        sheets = len({v[0] for v in sprite_map.values()})
        if os.environ.get("ONLY_DRAWN"):            # the artifact demo: only patents whose drawing is published
            patents = [p for p in patents if p["has_drawing"] or p.get("famous")]
    # Sprite sheets (only patents with a drawing get a slot).
    slot = 0
    sheet = None
    sheets = 0
    for p in ([] if sprite_map is not None else patents):
        if not p["has_drawing"]:
            p["sprite"] = None
            continue
        if slot % PER_SHEET == 0:
            if sheet is not None:
                sheet.save(f"{out}/img/s{sheets}.webp", "WEBP", quality=68)
                sheets += 1
            sheet = Image.new("L", (TILE_W * PER_ROW, TILE_H * PER_SHEET // PER_ROW), 255)
        i = slot % PER_SHEET
        try:
            sheet.paste(tile(Image.open(f"{drawings}/{p['id']}.webp")), ((i % PER_ROW) * TILE_W, (i // PER_ROW) * TILE_H))
        except Exception as e:  # noqa: BLE001
            print("bad image", p["id"], e)
        p["sprite"] = [f"s{sheets}", i]
        slot += 1
    if sheet is not None and slot % PER_SHEET:
        sheet.save(f"{out}/img/s{sheets}.webp", "WEBP", quality=68)
        sheets += 1
    if sprite_map is None:                            # record the layout so later shards can add to it
        json.dump({p["id"]: p["sprite"] for p in patents if p["sprite"]}, open(f"{out}/img/sprites.json", "w"), separators=(",", ":"))

    rel = related(patents)
    for i, p in enumerate(patents):
        p["chunk"] = i // DETAIL_CHUNK

    # patents.json, one short row per patent for the grid and feeds:
    # [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    # topic = the main CPC group of the patent's first (primary) code, e.g. "A61B5"; names in data/subcats.json
    # Official titles and owners live in search.json, loaded only when someone searches.
    def main_group(p):
        c = (p.get("cpc_codes") or [None])[0]
        return c.split("/")[0].replace(" ", "") if c and "/" in c else None
    score_of = (lambda p: p.get("triage_score") or 0) if os.environ.get("NO_FUN") else (lambda p: p.get("fun_score") or p.get("triage_score") or 0)
    compact = [[p["id"], p.get("headline") or p.get("plain_title") or p["title"], p.get("field"), p["careers"], score_of(p),   # enjoyment score once graded (NO_FUN=1 while a regrade is half done)
                p["sprite"], p.get("grant_date"), p["kind"][0], 1 if p.get("famous") else 0, p["chunk"],
                1 if p.get("plain_summary") else 0, 1 if p["id"] in story_of else 0,
                (p.get("assignee_type") or "company")[0] if p.get("assignee") else None,
                main_group(p)] for p in patents]
    # Topic names for the subcategory chips: plain names where written (tools/cpc/plain.json), else tidied official CPC titles.
    titles = json.load(open(os.path.join(HERE, "cpc", "titles.json"))); plain = json.load(open(os.path.join(HERE, "cpc", "plain.json")))
    used = {r[13] for r in compact if r[13]}; used |= {k[:4] for k in used}
    weak = lambda t: len(t) < 8 or t.lower().split(" ")[0] in ("details", "ict", "other", "arrangements", "methods", "apparatus")
    def name(k):
        if k in plain: return plain[k]
        t = titles.get(k, "")
        if len(k) > 4 and weak(t): t = (plain.get(k[:4]) or titles.get(k[:4], k)) + (": " + t.lower() if t else "")
        return t or k
    with gzip.open(f"{out}/data/subcats.json.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump({k: name(k) for k in sorted(used)}, f, ensure_ascii=False, separators=(",", ":"))
    by_id_deep = {p["id"]: p.get("deep") for p in patents}
    with gzip.open(f"{out}/data/search.json.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        f.write("[\n" + ",\n".join(json.dumps([p["id"], p["title"], p.get("assignee")], ensure_ascii=False, separators=(",", ":"))
                                      for p in patents) + "\n]\n")
    with gzip.open(f"{out}/data/patents.json.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in compact) + "\n]\n")

    for c in range(patents[-1]["chunk"] + 1):
        chunk = {p["id"]: {"title": p["title"], "owner": p.get("assignee"), "abstract": p.get("abstract"),
                           "summary": p.get("plain_summary"), "points": p.get("plain_points") or [],
                           "inventors": p.get("inventors") or [], "cpc": (p.get("cpc_codes") or [])[:10],
                           "related": rel.get(p["id"], [])}
                 for p in patents if p["chunk"] == c}
        for pid, row in chunk.items():                   # the "Go deeper" section, when the investigator has written one
            deep = by_id_deep.get(pid)
            if isinstance(deep, dict) and not deep.get("skipped"):
                row["deep"] = deep
        with gzip.open(f"{out}/data/detail-{c}.json.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            json.dump(chunk, f, ensure_ascii=False, separators=(",", ":"))

    # Owners: universities, institutes, government, companies with the most patents.
    owners = collections.defaultdict(lambda: {"n": 0, "type": "company", "fields": collections.Counter()})
    for p in patents:
        if p.get("assignee"):
            o = owners[p["assignee"]]
            o["n"] += 1
            o["type"] = p.get("assignee_type") or "company"
            o["fields"][p.get("field")] += 1
    top_owners = {}
    for kind in ("university", "institute", "government", "company"):
        ranked = sorted(((n, o) for n, o in owners.items() if o["type"] == kind), key=lambda x: -x[1]["n"])[:40]
        top_owners[kind] = [{"name": n, "n": o["n"], "field": o["fields"].most_common(1)[0][0]} for n, o in ranked]

    today = collections.defaultdict(list)
    for p in patents:
        if p.get("grant_date"):
            today[p["grant_date"][5:]].append(p["id"])
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total": len(patents),
        "with_drawing": sum(1 for p in patents if p["has_drawing"]),
        "with_summary": sum(1 for p in patents if p.get("plain_summary")),
        "sheets": sheets,
        "per_row": PER_ROW,
        "fields": [{"key": k, "label": cfg["label"], "n": sum(1 for p in patents if p.get("field") == k)}
                   for k, cfg in settings.FIELDS.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in patents if k in p["careers"])}
                    for k, v in CAREERS.items()],
        "famous": [p["id"] for p in patents if p.get("famous")],
        "owners": top_owners,
        "owner_counts": dict(collections.Counter(o["type"] for o in owners.values())),
        "stories": [{"patent": s["patent_id"], "field": s["field"], "headline": s["headline"], "summary": s["summary"],
                     "why": s["why_it_matters"], "points": s.get("key_points") or [], "score": s.get("score"),
                     "status": s["status"], "check": s.get("check_status"), "notes": s.get("check_notes")}
                    for s in stories if s["patent_id"] in {p["id"] for p in patents}],
        "on_this_day": {k: v[:12] for k, v in today.items()},
    }
    with open(f"{out}/data/meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"{len(patents)} patents, {meta['with_drawing']} with drawings on {sheets} sheets, "
          f"{patents[-1]['chunk'] + 1} detail chunks")


if __name__ == "__main__":
    main()
