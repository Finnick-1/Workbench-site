#!/usr/bin/env python3
"""
BUILD THE RESEARCH GRANTS LIBRARY in the same shape as the patent data, so the same page shows it.
Source: the US National Science Foundation's public award search service (free, no key). No AI: titles and
abstracts are the award's own, written by the researchers and NSF. Email addresses are not collected.

  collect:  python3 tools/build_grants.py collect RAW_DIR [FIRST_YEAR] [LAST_YEAR]   (one file per year; finished years are skipped)
  build:    python3 -I tools/build_grants.py build RAW_DIR OUT_DIR
  upload:   bash tools/upload_lib.sh OUT_DIR grants
"""
import calendar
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

API = "https://api.nsf.gov/services/v1/awards.json"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
FIELDS = ("id,title,abstractText,awardeeName,awardeeCity,awardeeStateCode,fundsObligatedAmt,estimatedTotalAmt,startDate,expDate,date,"
          "piFirstName,piLastName,fundProgramName,dirAbbr,orgLongName,orgLongName2,transType")
FIRST_YEAR, MAX_ROWS, DETAIL_CHUNK, RELATED = 2018, 120000, 400, 8

SHELVES = [   # (key, label, NSF directorate codes)
    ("mps", "Math, Physics & Chemistry", {"MPS"}), ("eng", "Engineering", {"ENG"}), ("cse", "Computing", {"CSE", "CISE"}),
    ("bio", "Biology", {"BIO"}), ("geo", "Earth, Oceans & Atmosphere", {"GEO"}), ("sbe", "People, Society & Economics", {"SBE"}),
    ("edu", "Education & Training", {"EDU", "EHR"}), ("tip", "Startups & New Technology", {"TIP"}),
]
TYPES = {   # the page's "careers" slot: key -> (label, group)
    "a1": ("Under $100,000", "Size of award"), "a2": ("$100,000 to $500,000", "Size of award"), "a3": ("$500,000 to $1 million", "Size of award"), "a4": ("Over $1 million", "Size of award"),
    "active": ("Still running", "Status"), "career": ("CAREER (early-career professors)", "Kind of award"), "sbir": ("Small business (SBIR/STTR)", "Kind of award"),
    "fellow": ("Fellowships", "Kind of award"), "reu": ("Undergraduate research sites", "Kind of award"), "coop": ("Cooperative agreements (centers & facilities)", "Kind of award"),
}
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "Washington, DC",
          "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
          "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
          "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
          "OR": "Oregon", "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
          "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "GU": "Guam", "VI": "US Virgin Islands"}
BOILER = re.compile(r"\s*This (award|project) reflects NSF'?s statutory mission and has been deemed worthy of support through evaluation using the Foundation'?s intellectual merit and broader impacts review criteria\.?", re.I)
STOP = set("the a an of in on for and or to with by from at as is are was were be this that its their collaborative research career project "
           "using based towards toward via new study understanding development sbir phase eager rui reu site".split())


def get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=180) as r:
                d = json.loads(r.read())["response"]
            if "award" in d:
                return d
            raise RuntimeError(str(d)[:120])
        except Exception as e:  # noqa: BLE001
            print("  hiccup", str(e)[:100], flush=True)
            time.sleep(15 * (attempt + 1))
    sys.exit("the NSF award service kept failing; try again later")


def collect(raw, first, last):
    """The service has no stable order, so paging through a month repeats some awards and skips others. Each month is
    therefore checked against the service's own count, and the days of a short month are fetched one by one."""
    os.makedirs(raw, exist_ok=True)
    today = datetime.date.today()

    def fetch(recs, start, end):
        offset, total = 0, 0
        while True:   # the service stops at 10,000 results per search
            d = get({"dateStart": start.strftime("%m/%d/%Y"), "dateEnd": end.strftime("%m/%d/%Y"), "rpp": 100, "offset": offset, "printFields": FIELDS})
            total = max(total, int((d.get("metadata") or {}).get("totalCount") or 0))
            for a in d["award"]:
                recs[a["id"]] = a
            offset += 100
            if len(d["award"]) < 100 or offset >= 9900:
                return total
            time.sleep(0.4)

    for year in range(first, last + 1):
        path, recs = os.path.join(raw, f"y{year}.jsonl"), {}
        if os.path.exists(path):   # start from what an earlier run saved; fetched awards replace their older copies
            for line in open(path, encoding="utf-8"):
                a = json.loads(line)
                recs[a["id"]] = a
        fresh = not recs or year >= today.year - 1   # the last two years are always fetched again (amounts and end dates change)
        short = 0
        for month in range(1, 13):
            first_day = datetime.date(year, month, 1)
            if first_day > today:
                break
            last_day = datetime.date(year, month, calendar.monthrange(year, month)[1])
            in_month = lambda: sum(1 for a in recs.values() if (a.get("date") or "")[:2] == f"{month:02d}" and (a.get("date") or "")[-4:] == str(year))
            total = fetch(recs, first_day, last_day) if fresh else int((get({"dateStart": first_day.strftime("%m/%d/%Y"), "dateEnd": last_day.strftime("%m/%d/%Y"),
                                                                             "rpp": 1, "printFields": "id"}).get("metadata") or {}).get("totalCount") or 0)
            for _ in range(3):
                if in_month() >= total:
                    break
                for day in range(1, last_day.day + 1):
                    fetch(recs, datetime.date(year, month, day), datetime.date(year, month, day))
            short += max(0, total - in_month())
        with open(path + ".part", "w", encoding="utf-8") as f:
            for a in recs.values():
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
        os.replace(path + ".part", path)
        print(f"{year}: {len(recs):,}" + (f" ({short:,} could not be fetched)" if short else ""), flush=True)
    print("collected through", last)


def clean(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", t).strip()


def iso(d):
    m = re.match(r"^(\d\d)/(\d\d)/(\d{4})$", d or "")
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else None


def money(n):
    return f"${n:,.0f}"


def related(rows):
    toks = {}
    for p in rows:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", p["name"].lower())) - STOP}
        t.add("f:" + p["field"])
        if p["program"]:
            t.add("p:" + p["program"])
        toks[p["id"]] = t
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(rows)
    weight = {t: math.log(n / len(ids)) * (2.0 if t[0] == "w" else 0.8 if t[0] == "p" else 0.3) for t, ids in index.items() if 1 < len(ids) <= 300}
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
            a = json.loads(line)
            aid, name, date = str(a.get("id") or ""), clean(a.get("title")), iso(a.get("date")) or iso(a.get("startDate"))
            if not re.match(r"^\d{7}$", aid) or aid in seen or len(name) < 8 or not date:
                continue
            seen.add(aid)
            try:
                amount = max(float(a.get("estimatedTotalAmt") or 0), float(a.get("fundsObligatedAmt") or 0))
            except ValueError:
                amount = 0
            start, end = iso(a.get("startDate")), iso(a.get("expDate"))
            abstract = BOILER.sub("", clean(a.get("abstractText")))
            program, trans, low = clean(a.get("fundProgramName")), clean(a.get("transType")), name.lower()
            types = ["a1" if amount < 100000 else "a2" if amount < 500000 else "a3" if amount < 1000000 else "a4"] if amount else []
            if end and end >= today_iso:
                types.append("active")
            if low.startswith("career:") or "CAREER" in name[:12]:
                types.append("career")
            if re.search(r"\b(sbir|sttr)\b", low + " " + program.lower()):
                types.append("sbir")
            if "fellowship" in low + program.lower() or trans == "Fellowship Award":
                types.append("fellow")
            if low.startswith("reu site") or "REU SITE" in program.upper():
                types.append("reu")
            if "Cooperative" in trans:
                types.append("coop")
            owner = clean(a.get("awardeeName")) or None
            otype = "u" if owner and re.search(r"Universit|College|Institute of Technology|School|Polytechnic", owner, re.I) else \
                "c" if owner and re.search(r"\b(Inc|LLC|Corp|Corporation|Co|Ltd|L\.L\.C|Company)\b\.?", owner, re.I) else "i"
            state = (a.get("awardeeStateCode") or "").upper()
            pi = clean(f"{a.get('piFirstName') or ''} {a.get('piLastName') or ''}")
            points = [x for x in [
                (f"Award: {money(amount)}" + (f" ({money(float(a['fundsObligatedAmt']))} paid out so far)" if a.get("fundsObligatedAmt") and 0 < float(a["fundsObligatedAmt"]) < amount else "")) if amount else None,
                f"Runs: {datetime.date.fromisoformat(start).strftime('%B %Y')} to {datetime.date.fromisoformat(end).strftime('%B %Y')}" if start and end else None,
                ("Where: " + ", ".join(x for x in [owner, clean(a.get("awardeeCity")).title(), STATES.get(state, state)] if x)) if owner else None,
                ("NSF program: " + program) if program else None,
                ("Part of NSF: " + clean(a.get("orgLongName"))) if a.get("orgLongName") else None,
                ("Kind of award: " + trans) if trans else None,
            ] if x]
            rows.append({"id": "NSF" + aid, "aid": aid, "name": name[:200], "program": program,
                         "field": next((k for k, _, codes in SHELVES if (a.get("dirAbbr") or "").upper() in codes), "other"), "types": types,
                         "owner": owner, "otype": otype, "date": date, "abstract": abstract[:4500] or None, "points": points, "pi": pi,
                         "topic": ("s" + state) if state in STATES else None, "evidence": f"NSF award {aid}" + (f" · {money(amount)}" if amount else ""),
                         "score": round(min(10, 3 + (1.5 if len(abstract) > 600 else 0 if len(abstract) > 150 else -2) + min(2.5, max(0, math.log10(amount + 1) - 4.3) * 1.3)
                                            + (1.5 if date >= "2025" else 0.8 if date >= "2022" else 0) + int(aid) % 100 / 100), 1)})
    if not rows:
        sys.exit("no awards to build from")
    collected = len(rows)
    rows.sort(key=lambda p: -p["score"])
    rows = rows[:MAX_ROWS]
    labels = {k: v for k, v, _ in SHELVES} | {"other": "Cross-Cutting & International"}
    rows.sort(key=lambda p: (list(labels).index(p["field"]), -p["score"], p["id"]))
    rel = related(rows)
    for i, p in enumerate(rows):
        p["chunk"] = i // DETAIL_CHUNK

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["name"], p["field"], p["types"], p["score"], None, None, "u", 0, p["chunk"],
                                                 1, 0, p["otype"] if p["owner"] else None, p["topic"]]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["name"] + " " + p["pi"] + " " + p["aid"], p["owner"]]) for p in rows) + "\n]\n")
    gz("subcats.json", dumps({"s" + k: v for k, v in STATES.items()}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            chunk[p["id"]] = {"title": p["name"], "owner": p["owner"], "abstract": p["abstract"], "summary": None, "points": p["points"],
                              "inventors": [p["pi"]] if p["pi"] else [], "cpc": [], "related": rel.get(p["id"], []),
                              "link": f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={p['aid']}", "pmc": None, "published": p["date"], "evidence": p["evidence"], "license": None}
        gz(f"detail-{c}.json", dumps(chunk))
    owners = {"u": collections.Counter(), "c": collections.Counter(), "i": collections.Counter()}
    ofield, today = collections.defaultdict(collections.Counter), collections.defaultdict(list)
    for p in sorted(rows, key=lambda p: -p["score"]):
        if p["owner"]:
            owners[p["otype"]][p["owner"]] += 1
            ofield[p["owner"]][p["field"]] += 1
        if len(today[p["date"][5:]]) < 12:
            today[p["date"][5:]].append(p["id"])
    top = lambda t: [{"name": n, "n": c, "field": ofield[n].most_common(1)[0][0]} for n, c in owners[t].most_common(40)]
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "grants",
        "total": len(rows), "with_drawing": 0, "with_summary": len(rows), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in rows if p["field"] == k)} for k, v in labels.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in rows if k in p["types"])} for k, v in TYPES.items()],
        "famous": [], "stories": [],
        "owners": {"university": top("u"), "institute": top("i"), "government": [], "company": top("c")},
        "owner_counts": {"university": len(owners["u"]), "institute": len(owners["i"]), "company": len(owners["c"])},
        "on_this_day": dict(today),
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{collected} collected, {len(rows)} kept, {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB, newest {max(p['date'] for p in rows)}, oldest {min(p['date'] for p in rows)}")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  types:", [(c["label"], c["n"]) for c in meta["careers"]])
    print("  no abstract:", sum(1 for p in rows if not p["abstract"]), " total dollars:", money(sum(float(re.sub(r"[^\d]", "", p["evidence"].split("$")[-1]) or 0) for p in rows if "$" in p["evidence"])))


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        this_year = datetime.date.today().year
        collect(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else FIRST_YEAR, int(sys.argv[4]) if len(sys.argv) > 4 else this_year)
    else:
        build(sys.argv[2], sys.argv[3])
