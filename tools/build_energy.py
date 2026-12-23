#!/usr/bin/env python3
"""
BUILD THE ENERGY LABS LIBRARY in the same shape as the patent data, so the same page shows it.
Source: OSTI.GOV, the US Department of Energy's research archive, through its public records API (free, no key).
No AI: titles and abstracts are the report's own. Only technical reports dated 2000 or later that have a full
document you can open are included.

  collect:  python3 tools/build_energy.py collect RAW_DIR      (one file per year; finished years are skipped)
  build:    python3 -I tools/build_energy.py build RAW_DIR OUT_DIR
  upload:   bash tools/upload_lib.sh OUT_DIR energy
"""
import collections
import datetime
import glob
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API = "https://www.osti.gov/api/v1/records"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
FIRST_YEAR, MAX_ROWS, DETAIL_CHUNK, RELATED = 2000, 120000, 400, 8

# shelf <- DOE subject category numbers (the two digits that start each subject), then words in the title
SHELVES = [
    ("nuclear", "Nuclear Power & Fuel", "05 07 11 21 22 38", r"reactor|nuclear fuel|fission|uranium|plutonium|spent fuel|isotope|neutron"),
    ("security", "National Security & Nonproliferation", "45 98", r"nonproliferation|safeguards|weapon|stockpile|explosive|detonat|treaty|security"),
    ("cleanup", "Waste & Site Cleanup", "12", r"radioactive waste|hanford|tank waste|remediation|decommission|cleanup|repository|vitrif|disposal"),
    ("renewable", "Solar, Wind & Renewables", "08 09 10 13 14 15 16 17", r"solar|photovoltaic|wind|biomass|biofuel|geothermal|hydropower|hydrogen|renewable|marine energy"),
    ("fossil", "Coal, Oil, Gas & Carbon Capture", "01 02 03 04 20", r"\bcoal\b|natural gas|petroleum|\boil\b|shale|carbon capture|co2 storage|sequestration|gasification"),
    ("grid", "Grid, Batteries & Efficiency", "24 25 30 32 33", r"\bgrid\b|battery|batteries|energy storage|transmission|buildings?\b|efficiency|vehicle|fuel cell|hvac|microgrid"),
    ("policy", "Energy Policy & Economics", "29", r"policy|market|economic|cost analysis|forecast|outlook|regulat"),
    ("physics", "Physics, Fusion & Accelerators", "43 46 70 71 72 73 74 75 79", r"accelerator|plasma|fusion|tokamak|collider|detector|quantum|laser|particle|neutrino|beam"),
    ("materials", "Materials & Chemistry", "36 37 40 77", r"alloy|material|catalys|polymer|corrosion|ceramic|nano|chemistry|chemical|coating"),
    ("computing", "Computing & Math", "97", r"software|algorithm|simulation|computing|machine learning|\bcode\b|exascale|model(l)?ing|data"),
    ("earth", "Environment, Climate & Earth", "54 58", r"climate|groundwater|environment|atmospher|soil|geolog|seismic|ecolog|emission|water"),
    ("bio", "Biology & Health", "59 60 61 62 63", r"biolog|genom|microb|health|dose|radiation protection|protein|medical|\bcell"),
    ("engineering", "Engineering & Instruments", "42 47", r"design|sensor|instrument|engineering|test|manufactur|facility"),
]
SHELVES = [(k, label, set(nums.split()), re.compile(words)) for k, label, nums, words in SHELVES]
LABS = [   # the page's "careers" slot: key -> (label, pattern in the research organization)
    ("lanl", "Los Alamos", r"Los Alamos"), ("sandia", "Sandia", r"Sandia"), ("llnl", "Lawrence Livermore", r"Lawrence Livermore"),
    ("ornl", "Oak Ridge", r"Oak Ridge National Lab"), ("pnnl", "Pacific Northwest", r"Pacific Northwest National"), ("nrel", "National Renewable Energy Lab", r"National Renewable Energy"),
    ("anl", "Argonne", r"Argonne"), ("inl", "Idaho", r"Idaho National"), ("lbnl", "Lawrence Berkeley", r"Lawrence Berkeley"), ("bnl", "Brookhaven", r"Brookhaven"),
    ("fnal", "Fermilab", r"Fermi National"), ("slac", "SLAC", r"SLAC|Stanford Linear"), ("srs", "Savannah River", r"Savannah River"), ("netl", "National Energy Technology Lab", r"National Energy Technology"),
    ("hanford", "Hanford Site", r"Hanford"), ("pppl", "Princeton Plasma Physics", r"Princeton Plasma"), ("jlab", "Jefferson Lab", r"Thomas Jefferson National"), ("ames", "Ames Lab", r"Ames (National )?Lab"),
]
LABS = [(k, label, re.compile(p)) for k, label, p in LABS]
STOP = set("the a an of in on for and or to with by from at as is are was were be this that its their report final technical study analysis results "
           "using based project program development evaluation assessment annual quarterly progress phase".split())


def get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=240) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  hiccup", str(e)[:80], flush=True)
            time.sleep(20 * (attempt + 1))
    sys.exit("OSTI.GOV kept failing; try again later")


def collect(raw):
    os.makedirs(raw, exist_ok=True)
    this_year, total = datetime.date.today().year, 0
    for year in range(FIRST_YEAR, this_year + 1):
        path = os.path.join(raw, f"y{year}.jsonl")
        if os.path.exists(path) and year < this_year - 1:   # the last two years are always fetched again
            total += sum(1 for _ in open(path, encoding="utf-8"))
            continue
        n, page = 0, 1
        with open(path + ".part", "w", encoding="utf-8") as f:
            while True:
                rows = get({"rows": 1000, "page": page, "has_fulltext": "true", "product_type": "Technical Report",
                            "publication_date_start": f"01/01/{year}", "publication_date_end": f"12/31/{year}"})
                for r in rows:
                    f.write(json.dumps({k: r.get(k) for k in ("osti_id", "title", "description", "publication_date", "report_number", "authors", "subjects",
                                                              "research_orgs", "sponsor_orgs", "doi", "links", "language")}, ensure_ascii=False) + "\n")
                n += len(rows)
                if len(rows) < 1000:
                    break
                page += 1
                time.sleep(1)
        os.replace(path + ".part", path)
        total += n
        print(f"{year}: {n:,}", flush=True)
    print("collected", total)


def clean(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", t).strip()


def related(rows):
    toks = {}
    for p in rows:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", p["name"].lower())) - STOP}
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


def build(raw, out):
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    rows, seen, today_iso = [], set(), datetime.date.today().isoformat()
    for path in sorted(glob.glob(os.path.join(raw, "y*.jsonl"))):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            oid, name, date = str(r.get("osti_id") or ""), clean(r.get("title")), (r.get("publication_date") or "")[:10]
            if not oid.isdigit() or oid in seen or len(name) < 8 or not re.match(r"^\d{4}-\d\d-\d\d$", date) or (r.get("language") or "English") != "English":
                continue
            seen.add(oid)
            if date > today_iso:   # some records carry a planned release date in the future; file them under the entry year
                date = today_iso
            subjects = [clean(s) for s in r.get("subjects") or [] if s]
            nums = [s[:2] for s in subjects if re.match(r"^\d\d ", s)]
            field = next((k for n in nums for k, _, codes, _w in SHELVES if n in codes), None) or next((k for k, _, _c, words in SHELVES if words.search(name.lower())), "other")
            orgs = [re.sub(r"\s*\((United States|US)\)\s*$", "", clean(o)) for o in r.get("research_orgs") or [] if o]
            labs = [k for k, _, pat in LABS if any(pat.search(o) for o in orgs)] or ["otherorg"]
            authors = [re.sub(r"\s*\[.*?\]|\s*\(ORCID:\w+\)", "", a).strip() for a in r.get("authors") or [] if a]
            authors = [" ".join(reversed(a.split(", ", 1))) if ", " in a else a for a in authors if a]
            abstract = clean(r.get("description"))
            links = {l.get("rel"): l.get("href") for l in r.get("links") or []}
            topics = [re.sub(r"^\d\d ", "", s).capitalize() for s in subjects if re.match(r"^\d\d ", s)]
            points = [x for x in [
                ("Report number: " + clean(r.get("report_number"))) if r.get("report_number") else None,
                ("Research done at: " + "; ".join(orgs[:3])) if orgs else None,
                ("Paid for by: " + "; ".join(clean(s) for s in (r.get("sponsor_orgs") or [])[:3])) if r.get("sponsor_orgs") else None,
                ("Subjects, as filed: " + "; ".join(topics[:4])) if topics else None,
            ] if x]
            quality = (2 if len(abstract) > 400 else 1 if len(abstract) > 120 else -1.5) + (1.5 if date >= "2020" else 0.7 if date >= "2010" else 0) + (0.5 if nums else 0)
            rows.append({"id": "OS" + oid, "oid": oid, "name": name[:200], "field": field, "labs": labs, "owner": orgs[0] if orgs else None, "date": date,
                         "abstract": abstract[:3500] or None, "points": points, "authors": authors, "pdf": links.get("fulltext"),
                         "evidence": "Technical report" + (f" {clean(r.get('report_number'))[:60]}" if r.get("report_number") else ""),
                         "score": round(min(10, max(1, 4 + quality + int(oid) % 100 / 100)), 1)})
    if not rows:
        sys.exit("no reports to build from")
    collected = len(rows)
    rows.sort(key=lambda p: -p["score"])
    rows = rows[:MAX_ROWS]
    labels = {k: v for k, v, _c, _w in SHELVES} | {"other": "Everything Else"}
    rows.sort(key=lambda p: (list(labels).index(p["field"]), -p["score"], p["id"]))
    rel = related(rows)
    for i, p in enumerate(rows):
        p["chunk"] = i // DETAIL_CHUNK
        p["topic"] = "y" + p["date"][:4]

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["name"], p["field"], p["labs"], p["score"], None, None, "u", 0, p["chunk"],
                                                 1, 0, "g" if p["owner"] else None, p["topic"]]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["name"] + " " + " ".join(p["authors"][:3]), p["owner"]]) for p in rows) + "\n]\n")
    years = sorted({p["topic"] for p in rows})
    gz("subcats.json", dumps({y: y[1:] for y in years}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            a = p["authors"]
            chunk[p["id"]] = {"title": p["name"], "owner": p["owner"], "abstract": p["abstract"], "summary": None, "points": p["points"],
                              "inventors": a[:12] + ([f"and {len(a) - 12} more"] if len(a) > 12 else []), "cpc": [], "related": rel.get(p["id"], []),
                              "link": f"https://www.osti.gov/biblio/{p['oid']}", "pmc": p["pdf"], "published": p["date"], "evidence": p["evidence"], "license": None}
        gz(f"detail-{c}.json", dumps(chunk))
    owners, ofield, today = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(list)
    for p in sorted(rows, key=lambda p: -p["score"]):
        if p["owner"]:
            owners[p["owner"]] += 1
            ofield[p["owner"]][p["field"]] += 1
        if len(today[p["date"][5:]]) < 12:
            today[p["date"][5:]].append(p["id"])
    lab_labels = [(k, v) for k, v, _ in LABS] + [("otherorg", "Other labs, companies & universities")]
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "energy",
        "total": len(rows), "with_drawing": 0, "with_summary": len(rows), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in rows if p["field"] == k)} for k, v in labels.items()],
        "careers": [{"key": k, "label": v, "group": "Where the work was done", "n": sum(1 for p in rows if k in p["labs"])} for k, v in lab_labels],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "company": [],
                   "government": [{"name": n, "n": c, "field": ofield[n].most_common(1)[0][0]} for n, c in owners.most_common(40)]},
        "owner_counts": {"government": len(owners)},
        "on_this_day": dict(today),
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{collected} collected, {len(rows)} kept, {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB, newest {max(p['date'] for p in rows)}")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  labs:", [(c["label"], c["n"]) for c in meta["careers"]])
    print("  no abstract:", sum(1 for p in rows if not p["abstract"]))


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(sys.argv[2])
    else:
        build(sys.argv[2], sys.argv[3])
