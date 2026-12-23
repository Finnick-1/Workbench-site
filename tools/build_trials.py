#!/usr/bin/env python3
"""
BUILD THE CLINICAL TRIALS LIBRARY in the same shape as the patent data, so the same page shows it.
Source: ClinicalTrials.gov (US National Library of Medicine), through its public data API. Free, no key, no AI:
every line shown is a field the study's sponsor entered. No contact names, phone numbers or emails are kept.

Three groups of studies are collected: recruiting now, opening soon, and finished since 2022 with results posted.

  collect:  python3 tools/build_trials.py collect RAW.jsonl
  build:    python3 -I tools/build_trials.py build RAW.jsonl OUT_DIR
  upload:   bash tools/upload_lib.sh OUT_DIR trials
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

API = "https://clinicaltrials.gov/api/v2/studies"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
FIELDS = ("NCTId,BriefTitle,OfficialTitle,OverallStatus,StartDate,PrimaryCompletionDate,CompletionDate,StudyFirstPostDate,LastUpdatePostDate,"
          "LeadSponsorName,LeadSponsorClass,BriefSummary,Condition,Keyword,StudyType,Phase,DesignAllocation,DesignMasking,EnrollmentCount,"
          "InterventionType,InterventionName,HealthyVolunteers,Sex,MinimumAge,MaximumAge,StdAge,LocationCity,LocationState,LocationCountry,"
          "ConditionBrowseModule,HasResults")
GROUPS = [("recruiting", {"filter.overallStatus": "RECRUITING"}),
          ("soon", {"filter.overallStatus": "NOT_YET_RECRUITING"}),
          ("results", {"aggFilters": "results:with", "filter.advanced": "AREA[CompletionDate]RANGE[2022-01-01,MAX]"})]
DETAIL_CHUNK, RELATED = 400, 8

# shelf <- the study's conditions as ClinicalTrials.gov files them under MeSH disease groups (the "ancestors" of each
# condition), first match in this order; studies with no filed condition fall back to words in their condition text
SHELVES = [
    ("cancer", "Cancer", r"neoplasms", r"cancer|carcinoma|tumou?r|leukemia|lymphoma|melanoma|sarcoma|myeloma|glioma|oncolog"),
    ("heart", "Heart & Blood", r"cardiovascular diseases|hemic and lymphatic diseases", r"heart|cardiac|cardio|stroke|hypertension|blood pressure|coronary|atrial|vascular|anemia|thrombo"),
    ("brain", "Brain & Nerves", r"nervous system diseases", r"alzheimer|parkinson|epilep|dementia|multiple sclerosis|migraine|neuro|brain|spinal|pain"),
    ("mind", "Mental Health & Behavior", r"mental disorders|behavioral symptoms|behavior and behavior mechanisms", r"depress|anxiety|schizo|bipolar|autism|adhd|ptsd|addiction|alcohol|smoking|substance|stress|sleep|mental"),
    ("infection", "Infections", r"^infections$|virus diseases|bacterial infections and mycoses|parasitic diseases", r"covid|hiv|influenza|infect|hepatitis|tubercul|malaria|sepsis|vaccin|pneumonia"),
    ("metabolic", "Diabetes, Hormones & Nutrition", r"nutritional and metabolic diseases|endocrine system diseases", r"diabet|obes|thyroid|metabolic|nutrition|weight|cholesterol|vitamin"),
    ("breathing", "Lungs & Breathing", r"respiratory tract diseases", r"asthma|copd|lung|pulmonary|respirat|breath"),
    ("digestive", "Stomach, Gut & Liver", r"digestive system diseases", r"crohn|colitis|liver|hepatic|bowel|gastr|intestin|pancrea|reflux"),
    ("bones", "Muscles, Bones & Joints", r"musculoskeletal diseases", r"arthritis|osteo|fracture|muscle|joint|knee|hip|back pain|spine|tendon"),
    ("immune", "Immune System", r"immune system diseases", r"lupus|allerg|autoimmun|transplant|immun"),
    ("skin", "Skin", r"skin and connective tissue diseases", r"psoriasis|eczema|dermat|acne|skin|wound"),
    ("kidney", "Kidneys, Bladder & Reproductive Health", r"urogenital diseases|female urogenital diseases and pregnancy complications|male urogenital diseases", r"kidney|renal|bladder|urin|prostate|fertil|menopause|endometri|pregnan|contracept"),
    ("eyes", "Eyes, Ears, Nose & Mouth", r"eye diseases|otorhinolaryngologic diseases|stomatognathic diseases", r"eye|retina|glaucoma|macular|vision|hearing|tinnitus|dental|tooth|teeth|periodon|sinus|oral"),
    ("injury", "Injuries, Surgery & Recovery", r"wounds and injuries|chemically-induced disorders|poisoning", r"injur|trauma|burn|surgery|surgical|anesthe|postoperative|rehabilitation"),
    ("newborn", "Newborns & Inherited Conditions", r"congenital, hereditary, and neonatal diseases and abnormalities", r"congenital|genetic|hereditary|neonat|preterm|premature|infant|newborn"),
]
SHELVES = [(k, label, re.compile(mesh), re.compile(words)) for k, label, mesh, words in SHELVES]
TYPES = {   # the page's "careers" slot: key -> (label, group)
    "recruiting": ("Recruiting now", "Status"), "soon": ("Opening soon", "Status"), "results": ("Finished, results posted", "Status"),
    "p1": ("Phase 1 (first tests in people)", "Stage"), "p2": ("Phase 2 (does it work?)", "Stage"), "p3": ("Phase 3 (large comparison)", "Stage"),
    "p4": ("Phase 4 (after approval)", "Stage"), "nodrug": ("Not a drug study", "Stage"), "observe": ("Observational (no treatment given)", "Stage"),
    "us": ("Has a US site", "Where"), "healthy": ("Takes healthy volunteers", "Who"), "kids": ("Open to children", "Who"),
}
STOP = set("the a an of in on for and or to with by from at as is are was were be this that study studies trial trials patients patient "
           "effect effects evaluation evaluate versus compared comparison treatment clinical phase safety efficacy using among".split())


def get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=180) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  hiccup", str(e)[:80], flush=True)
            time.sleep(15 * (attempt + 1))
    sys.exit("ClinicalTrials.gov kept failing; try again later")


def collect(path):
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for name, flt in GROUPS:
            token, got = None, 0
            while True:
                d = get({"pageSize": 1000, "fields": FIELDS, **flt, **({"pageToken": token} if token else {})})
                for s in d.get("studies", []):
                    f.write(json.dumps({"g": name, "s": s}, ensure_ascii=False) + "\n")
                got += len(d.get("studies", []))
                token = d.get("nextPageToken")
                if not token:
                    break
                time.sleep(1.2)
            print(f"{name}: {got:,}", flush=True)
            n += got
    print("collected", n)


def clean(t):
    return re.sub(r"\s+", " ", t or "").strip()


def age(a):
    m = re.match(r"(\d+) (Year|Month|Week|Day)", a or "")
    return None if not m else f"{m.group(1)} {m.group(2).lower()}{'s' if m.group(1) != '1' else ''}"


def month(d):
    try:
        return datetime.date.fromisoformat((d + "-01")[:10]).strftime("%B %Y")
    except (TypeError, ValueError):
        return None


def related(rows):
    toks = {}
    for p in rows:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", (p["name"] + " " + " ".join(p["conds"])).lower())) - STOP}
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


def build(path, out):
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    rows, seen, countries = [], {}, {}
    for line in open(path, encoding="utf-8"):
        rec = json.loads(line)
        group, s = rec["g"], rec["s"]
        ps, ds = s.get("protocolSection") or {}, s.get("derivedSection") or {}
        ident, status, design = ps.get("identificationModule") or {}, ps.get("statusModule") or {}, ps.get("designModule") or {}
        nct, name = ident.get("nctId"), clean(ident.get("briefTitle"))
        if not re.match(r"^NCT\d{8}$", nct or "") or len(name) < 8:
            continue
        if nct in seen:   # a study can be in two groups (recruiting and already has results): keep both labels
            if group not in seen[nct]["types"]:
                seen[nct]["types"].insert(0, group)
            continue
        elig, arms = ps.get("eligibilityModule") or {}, ps.get("armsInterventionsModule") or {}
        sponsor = (ps.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}
        conds = [clean(c) for c in (ps.get("conditionsModule") or {}).get("conditions") or []][:6]
        cb = ds.get("conditionBrowseModule") or {}
        groups = [(m.get("term") or "").lower() for m in (cb.get("meshes") or []) + (cb.get("ancestors") or [])]
        text = " ".join(conds).lower()
        field = next((k for k, _, mesh, _w in SHELVES if any(mesh.search(g) for g in groups)), None) or next((k for k, _, _m, words in SHELVES if words.search(text)), "other")
        locs = (ps.get("contactsLocationsModule") or {}).get("locations") or []
        ctry = collections.Counter(l.get("country") for l in locs if l.get("country"))
        top_country = "United States" if "United States" in ctry else (ctry.most_common(1)[0][0] if ctry else None)
        phases, stype = design.get("phases") or [], design.get("studyType")
        types = [group]
        if stype == "OBSERVATIONAL":
            types.append("observe")
        elif "NA" in phases or not phases:
            types.append("nodrug")
        else:
            types += [k for k, p in (("p1", "PHASE1"), ("p1", "EARLY_PHASE1"), ("p2", "PHASE2"), ("p3", "PHASE3"), ("p4", "PHASE4")) if p in phases and k not in types]
        if "United States" in ctry:
            types.append("us")
        if elig.get("healthyVolunteers"):
            types.append("healthy")
        if "CHILD" in (elig.get("stdAges") or []):
            types.append("kids")
        enroll = (design.get("enrollmentInfo") or {}).get("count") or 0
        start = (status.get("startDateStruct") or {}).get("date")
        end = (status.get("completionDateStruct") or {}).get("date")
        treat = []
        for i in arms.get("interventions") or []:
            t = clean(i.get("name"))
            if t and t.lower() not in [x.lower() for x in treat]:
                treat.append(t)
        lo, hi = age(elig.get("minimumAge")), age(elig.get("maximumAge"))
        ages = f"ages {lo} to {hi}" if lo and hi else f"ages {lo} and up" if lo else f"up to {hi}" if hi else "any age"
        sex = {"ALL": "all sexes", "FEMALE": "female only", "MALE": "male only"}.get(elig.get("sex"), "")
        cities = []
        for l in locs:
            c = ", ".join(x for x in (l.get("city"), l.get("state") if l.get("country") == "United States" else l.get("country")) if x)
            if c and c not in cities:
                cities.append(c)
        phase_txt = {"p1": "Phase 1", "p2": "Phase 2", "p3": "Phase 3", "p4": "Phase 4"}
        stage = "/".join(phase_txt[t] for t in types if t in phase_txt) or ("Observational study" if "observe" in types else "Not a drug study")
        points = [x for x in [
            ("Conditions: " + "; ".join(conds)) if conds else None,
            ("What is being tested: " + "; ".join(treat[:6]) + (f"; and {len(treat) - 6} more" if len(treat) > 6 else "")) if treat else None,
            f"Who can take part: {ages}{', ' + sex if sex else ''}{'; healthy volunteers accepted' if elig.get('healthyVolunteers') else ''}",
            ("Where: " + "; ".join(cities[:5]) + (f"; and {len(cities) - 5} more places" if len(cities) > 5 else "")) if cities else None,
            "Timing: " + ", ".join(x for x in [("started " + month(start)) if month(start) and start <= datetime.date.today().isoformat() else ("planned start " + month(start)) if month(start) else None,
                                               ("ends " + month(end)) if month(end) else None] if x) if (month(start) or month(end)) else None,
            (f"Size: {enroll:,} participants") if enroll else None,
        ] if x]
        score = 3 + (2 if group == "recruiting" else 1.5 if group == "results" else 1) + (1 if "us" in types else 0) + (1.5 if "p3" in types else 0.8 if "p2" in types or "p4" in types else 0) \
            + min(1.5, math.log10(enroll + 1) / 3) + int(nct[3:]) % 100 / 100
        row = {"id": nct, "name": name[:180], "title": clean(ident.get("officialTitle")) or name, "field": field, "types": types, "conds": conds,
               "owner": clean(sponsor.get("name")) or None, "otype": {"INDUSTRY": "c", "NIH": "g", "FED": "g", "OTHER_GOV": "g"}.get(sponsor.get("class"), "i"),
               "abstract": clean((ps.get("descriptionModule") or {}).get("briefSummary"))[:3000], "points": points, "start": start if re.match(r"^\d{4}-\d\d-\d\d$", start or "") else None,
               "country": top_country, "score": round(min(10, score), 1),
               "evidence": " · ".join(x for x in [TYPES[group][0], stage, {"RANDOMIZED": "Randomized"}.get((design.get("designInfo") or {}).get("allocation"))] if x)}
        if top_country:
            row["topic"] = countries.setdefault(top_country, f"c{len(countries):03d}")
        seen[nct] = row
        rows.append(row)
    if not rows:
        sys.exit("no studies to build from")
    labels = {k: v for k, v, _m, _w in SHELVES} | {"other": "Other Conditions & Healthy Volunteers"}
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
                                                 1, 0, p["otype"] if p["owner"] else None, p.get("topic")]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"] + " " + "; ".join(p["conds"][:3]), p["owner"]]) for p in rows) + "\n]\n")
    gz("subcats.json", dumps({k: c for c, k in countries.items()}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            chunk[p["id"]] = {"title": p["title"], "owner": p["owner"], "abstract": p["abstract"] or None, "summary": None, "points": p["points"], "inventors": [],
                              "cpc": [], "related": rel.get(p["id"], []), "link": f"https://clinicaltrials.gov/study/{p['id']}", "pmc": None,
                              "published": p["start"], "evidence": p["evidence"], "license": None}
        gz(f"detail-{c}.json", dumps(chunk))
    owners = {"c": collections.Counter(), "g": collections.Counter(), "i": collections.Counter()}
    ofield = collections.defaultdict(collections.Counter)
    for p in rows:
        if p["owner"]:
            owners[p["otype"]][p["owner"]] += 1
            ofield[p["owner"]][p["field"]] += 1
    top = lambda t: [{"name": n, "n": c, "field": ofield[n].most_common(1)[0][0]} for n, c in owners[t].most_common(40)]
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "trials",
        "total": len(rows), "with_drawing": 0, "with_summary": len(rows), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in rows if p["field"] == k)} for k, v in labels.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in rows if k in p["types"])} for k, v in TYPES.items()],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": top("i"), "government": top("g"), "company": top("c")},
        "owner_counts": {"institute": len(owners["i"]), "government": len(owners["g"]), "company": len(owners["c"])},
        "on_this_day": {},
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{len(rows)} studies, {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  types:", [(c["label"], c["n"]) for c in meta["careers"]])


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(sys.argv[2])
    else:
        build(sys.argv[2], sys.argv[3])
