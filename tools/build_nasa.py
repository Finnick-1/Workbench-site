#!/usr/bin/env python3
"""
BUILD THE NASA LIBRARY (public NASA and NACA technical reports) in the same shape as the patent data, so the
same page shows it. No AI: titles and abstracts are NASA's own; shelves come from NASA's subject categories.

Input   RAW_DIR/y<year>.jsonl from tools/nasa_collect.py
Output  OUT/meta.json, patents.json.gz, search.json.gz, subcats.json.gz, detail-<n>.json.gz
        (uploaded to Cloudflare R2 under nasa/ by tools/upload_lib.sh)

Usage: python3 -I tools/build_nasa.py OUT_DIR RAW_DIR
"""
import collections
import datetime
import glob
import gzip
import html
import json
import math
import os
import re
import sys
import time

DETAIL_CHUNK, RELATED, MAX_ROWS = 400, 8, 120000

FIELDS = {
    "aircraft": "Aircraft & Flight",
    "rockets": "Rockets & Spacecraft",
    "crew": "Astronauts & Life in Space",
    "planets": "Moon, Planets & the Sun",
    "universe": "Stars & the Universe",
    "earth": "Earth, Weather & Climate",
    "materials": "Materials & Structures",
    "engines": "Engines, Energy & Heat",
    "electronics": "Electronics, Computers & Robots",
    "physics": "Physics & Math",
    "people": "History, Management & Policy",
    "other": "Everything Else",
}
# NASA subject category -> shelf, by the first rule whose words appear in the category name
RULES = [
    ("crew", r"aerospace medicine|man/system|life support|life sciences|behavioral|exobiology|biolog"),
    ("planets", r"lunar|planetary|solar physics|space radiation|space sciences"),
    ("universe", r"astronomy|astrophysics"),
    ("earth", r"earth resources|remote sensing|meteorology|climatology|geophysics|oceanography|environment|geoscience"),
    ("aircraft", r"aerodynamics|aircraft|aeronautics|air transportation|avionics"),
    ("rockets", r"spacecraft|launch vehicles|space transportation|space vehicles|astronautics|astrodynamics|ground support|space communications|space processing|propulsion and power"),
    ("materials", r"materials|composite|metals|metallic|chemistry|structural mechanics"),
    ("engines", r"fluid mechanics|thermodynamics|heat transfer|energy production|propellants|fuels|mechanical engineering|nuclear|engineering \(general\)|quality assurance"),
    ("electronics", r"electronics|communications|computer|cybernetics|robotics|instrumentation|optics|lasers|masers|systems analysis|statistics|numerical|mathematical"),
    ("physics", r"physics|acoustics|plasma|mathemat"),
    ("people", r"administration|management|economics|law|political|social|documentation|information science|general|urban|technology utilization"),
]
RULES = [(k, re.compile(rx)) for k, rx in RULES]
# record types (the page's "careers" slot): key -> (label, group)
TYPES = {
    "tm": ("Technical Memos & Notes", "NASA report series"), "cr": ("Contractor Reports", "NASA report series"),
    "sp": ("Special Publications & Books", "NASA report series"), "naca": ("NACA Reports (before 1958)", "NASA report series"),
    "brief": ("Tech Briefs", "NASA report series"), "patent": ("NASA Patents", "NASA report series"),
    "conf": ("Conference Papers", "Papers & talks"), "journal": ("Journal Articles", "Papers & talks"),
    "talk": ("Presentations & Posters", "Papers & talks"), "thesis": ("Theses", "Papers & talks"),
    "video": ("Videos", "Papers & talks"), "misc": ("Other Reports", "Papers & talks"),
}
# reports with no subject category (most of the oldest ones) are shelved by words in their titles
TITLE_RULES = [(k, re.compile(rx)) for k, rx in [
    ("crew", r"\b(astronaut\w*|crew\w*|pilot\w*|human|medical|physiolog\w*|weightless\w*|space suit\w*|habitat\w*|biolog\w*)"),
    ("planets", r"\b(moon|lunar|mars|martian|venus|jupiter|saturn|mercury|planet\w*|asteroid\w*|comet\w*|solar wind|sun|meteor\w*)"),
    ("universe", r"\b(star|stars|stellar|galax\w*|cosmic|telescope\w*|x-ray|gamma-ray|nebula\w*|black holes?|cosmolog\w*)"),
    ("earth", r"\b(earth|atmospher\w*|weather|climate|ocean\w*|ozone|hurricane\w*|landsat|cloud\w*|rainfall|ice|snow|vegetation|crop\w*)"),
    ("aircraft", r"\b(airplane\w*|aircraft|airfoil\w*|wing\w*|wind[- ]tunnel\w*|propeller\w*|helicopter\w*|rotor\w*|flutter|supersonic|subsonic|transonic|hypersonic|airship\w*|seaplane\w*|flight|aerodynamic\w*|landing gear|stall\w*|boundary layer)"),
    ("rockets", r"\b(rocket\w*|spacecraft|satellite\w*|launch\w*|orbit\w*|shuttle|apollo|saturn v|gemini|skylab|space station|reentry|re-entry|booster\w*|payload\w*|trajector\w*)"),
    ("materials", r"\b(alloy\w*|steel\w*|aluminum|titanium|composite\w*|fatigue|corrosion|ceramic\w*|polymer\w*|welding|weld\w*|stress\w*|buckling|plates?|shells?|beams?|material\w*|coating\w*)"),
    ("engines", r"\b(engine\w*|turbine\w*|compressor\w*|combustion|fuel\w*|heat transfer|cooling|nozzle\w*|jet|turbojet\w*|ramjet\w*|propulsion|lubricat\w*|bearing\w*|battery|batteries|solar cell\w*|reactor\w*)"),
    ("electronics", r"\b(computer\w*|software|program\w*|algorithm\w*|antenna\w*|radar|circuit\w*|sensor\w*|telemetry|data|robot\w*|laser\w*|optical|electronic\w*|control system\w*|simulation\w*)"),
    ("physics", r"\b(plasma\w*|magnetic|quantum|acoustic\w*|noise|theor\w*|equation\w*|numerical|mathematical)"),
    ("people", r"\b(history|management|budget\w*|policy|program plan|annual report|bibliograph\w*|index|conference|symposium|proceedings|education)"),
]]
STOP = set("the a an of in on for and or to with by from at as is are was were be this that its their report study analysis results "
           "using based nasa technical final volume part effects effect test tests system systems".split())


def rtype(r):
    t, name = (r.get("type") or ""), (r.get("typeName") or "").lower()
    if "naca" in name:
        return "naca"
    if "tech brief" in name:
        return "brief"
    if "patent" in name:
        return "patent"
    if t in ("TECHNICAL_MEMORANDUM", "TECHNICAL_PUBLICATION") or "technical note" in name or "technical paper" in name or "technical report" in name:
        return "tm"
    if t in ("CONTRACTOR_REPORT", "CONTRACTOR_OR_GRANTEE_REPORT"):
        return "cr"
    if t in ("SPECIAL_PUBLICATION", "BOOK", "BOOK_CHAPTER", "CONFERENCE_PROCEEDINGS"):
        return "sp"
    if t in ("CONFERENCE_PAPER", "ABSTRACT", "EXTENDED_ABSTRACT"):
        return "conf"
    if t in ("PREPRINT", "REPRINT", "ACCEPTED_MANUSCRIPT"):
        return "journal"
    if t in ("PRESENTATION", "POSTER"):
        return "talk"
    if t == "THESIS_DISSERTATION":
        return "thesis"
    if t == "VIDEO":
        return "video"
    return "misc"


def clean(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def related(rows):
    toks = {}
    for p in rows:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", p["title"].lower())) - STOP}
        t.add("f:" + p["field"])
        toks[p["id"]] = t
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(rows)
    weight = {t: math.log(n / len(ids)) * (2.0 if t[0] == "w" else 0.3) for t, ids in index.items() if 1 < len(ids) <= 300}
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


def main():
    out, raw = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    rows, seen, total = [], set(), 0
    for path in sorted(glob.glob(os.path.join(raw, "y*.jsonl"))):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            total += 1
            title = clean(r.get("title"))
            if not r.get("id") or r["id"] in seen or len(title) < 8:
                continue
            seen.add(r["id"])
            cats = [clean(c) for c in r.get("cats") or []]
            field = next((k for c in cats for k, rx in RULES if rx.search(c.lower())), None) or next((k for k, rx in TITLE_RULES if rx.search(title.lower())), "other")
            typ = rtype(r)
            date = r.get("date") if re.match(r"^(19|20)\d\d-\d\d-\d\d$", r.get("date") or "") else None
            ab = clean(r.get("abstract"))
            year = int(date[:4]) if date else 0
            quality = (3 if len(ab) > 200 else 0) + (2 if typ in ("tm", "sp", "naca", "brief") else 1 if typ in ("cr", "conf", "journal") else 0) \
                + (3 if 1958 <= year <= 1972 else 1 if year >= 2015 else 0) + (5 if typ == "naca" or 0 < year < 1958 else 0) + (1 if r.get("pdf") else 0) + (1 if field != "other" else 0)
            h = int(r["id"]) % 1000 / 1000
            rows.append({"id": f"NA{r['id']}", "nid": r["id"], "title": title[:300], "abstract": ab, "field": field, "types": [typ], "date": date,
                         "owner": r.get("center") or r.get("org") or None, "authors": r.get("authors") or [], "pdf": r.get("pdf"), "journal": r.get("journal"),
                         "typeName": r.get("typeName") or TYPES[typ][0], "cats": cats, "quality": quality, "score": round(min(10, 2 + min(quality, 7) + 1.5 * h), 1)})
    rows.sort(key=lambda p: (-p["quality"], -p["score"]))
    dropped = max(0, len(rows) - MAX_ROWS)
    rows = rows[:MAX_ROWS]   # keeps the page quick; the early NACA years are kept whole; the reports left out are later ones with no abstract and no NASA report series
    rows.sort(key=lambda p: (list(FIELDS).index(p["field"]), -p["score"], p["id"]))
    rel = related(rows)
    for i, p in enumerate(rows):
        p["chunk"] = i // DETAIL_CHUNK
        p["decade"] = (p["date"][:3] + "0s") if p["date"] else None

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    # date is left empty on purpose (no weekly issues); the real date is in the detail record and the decade is the topic.
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["title"][:180], p["field"], p["types"], p["score"], None, None, "u", 0, p["chunk"],
                                                 0, 0, "g" if p["owner"] else None, p["decade"]]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"], p["owner"]]) for p in rows) + "\n]\n")
    decades = sorted({p["decade"] for p in rows if p["decade"]})
    gz("subcats.json", dumps({d: d for d in decades} | {d[:4]: d for d in decades}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            a = p["authors"]
            chunk[p["id"]] = {"title": p["title"], "owner": p["owner"], "abstract": p["abstract"] or None, "summary": None, "points": [],
                              "inventors": a[:12] + ([f"and {len(a) - 12} more"] if len(a) > 12 else []), "cpc": [], "related": rel.get(p["id"], []),
                              "link": f"https://ntrs.nasa.gov/citations/{p['nid']}", "pmc": ("https://ntrs.nasa.gov" + p["pdf"]) if p["pdf"] else None,
                              "published": p["date"], "license": None,
                              "evidence": " · ".join([p["typeName"]] + p["cats"][:2] + ([p["journal"].strip()] if p["journal"] else []))}
        gz(f"detail-{c}.json", dumps(chunk))
    owners = collections.defaultdict(lambda: {"n": 0, "fields": collections.Counter()})
    today = collections.defaultdict(list)
    for p in sorted(rows, key=lambda p: -p["score"]):
        if p["owner"]:
            owners[p["owner"]]["n"] += 1
            owners[p["owner"]]["fields"][p["field"]] += 1
        if p["date"] and len(today[p["date"][5:]]) < 12:
            today[p["date"][5:]].append(p["id"])
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "nasa",
        "total": len(rows), "with_drawing": 0, "with_summary": 0, "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in rows if p["field"] == k)} for k, v in FIELDS.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in rows if k in p["types"])} for k, v in TYPES.items()],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "company": [],
                   "government": [{"name": n, "n": o["n"], "field": o["fields"].most_common(1)[0][0]} for n, o in sorted(owners.items(), key=lambda x: -x[1]["n"])[:40]]},
        "owner_counts": {"government": len(owners)},
        "on_this_day": dict(today),
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{total} collected, {len(rows)} kept ({dropped} left out), {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  types:", [(c["label"], c["n"]) for c in meta["careers"]])
    print("  decades:", sorted(collections.Counter(p["decade"] for p in rows if p["decade"]).items()))


if __name__ == "__main__":
    main()
