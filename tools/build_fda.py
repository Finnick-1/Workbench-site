#!/usr/bin/env python3
"""
BUILD THE FDA DEVICES LIBRARY in the same shape as the patent data, so the same page shows it.
Source: openFDA bulk files from the US Food and Drug Administration (free, no key). No AI: every line is a field
from the FDA's own records. Contact names, phone numbers and street addresses are not copied.

What goes in: devices cleared through the 510(k) route since 2005, every original premarket approval (PMA),
and recalls posted since 2013 plus any recall still open.

  download:  python3 tools/build_fda.py download DL_DIR      (three zip files, about 550 MB; unzips them)
  build:     python3 -I tools/build_fda.py build DL_DIR OUT_DIR
  upload:    bash tools/upload_lib.sh OUT_DIR fda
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
import urllib.request
import zipfile

DETAIL_CHUNK, RELATED = 400, 8
SHELVES = {   # FDA review panel -> (key, label)
    "Cardiovascular": ("heart", "Heart & Blood Vessels"), "Orthopedic": ("bones", "Bones & Joints"),
    "General, Plastic Surgery": ("surgery", "Surgery & Wound Care"), "General Hospital": ("hospital", "Hospital & Home Care"),
    "Radiology": ("imaging", "Imaging & Scanners"), "Clinical Chemistry": ("labs", "Lab Tests"), "Clinical Toxicology": ("labs", "Lab Tests"),
    "Hematology": ("labs", "Lab Tests"), "Immunology": ("labs", "Lab Tests"), "Pathology": ("labs", "Lab Tests"), "Medical Genetics": ("labs", "Lab Tests"),
    "Microbiology": ("germs", "Infection Tests"), "Dental": ("dental", "Dental"), "Gastroenterology, Urology": ("gut", "Stomach, Kidneys & Bladder"),
    "Anesthesiology": ("breathing", "Breathing & Anesthesia"), "Neurology": ("brain", "Brain & Nerves"), "Physical Medicine": ("rehab", "Mobility & Rehab"),
    "Ophthalmic": ("eyes", "Eyes"), "Obstetrics/Gynecology": ("women", "Pregnancy & Women's Health"), "Ear, Nose, Throat": ("ent", "Ear, Nose & Throat"),
}
ORDER = ["heart", "bones", "surgery", "hospital", "imaging", "labs", "germs", "dental", "gut", "breathing", "brain", "rehab", "eyes", "women", "ent", "other"]
LABELS = {k: v for k, v in SHELVES.values()} | {"other": "Other Devices"}
TYPES = {   # the page's "careers" slot: key -> (label, group)
    "cleared": ("Cleared for sale (510(k))", "Decision"), "approved": ("Approved (PMA, highest-risk devices)", "Decision"), "denovo": ("New kind of device (De Novo)", "Decision"),
    "recall": ("Recalls", "Recalls"), "open": ("Recall still open", "Recalls"),
    "c1": ("Class I (lowest risk)", "Risk class"), "c2": ("Class II (moderate risk)", "Risk class"), "c3": ("Class III (highest risk)", "Risk class"),
}
SMALL = set("a an and as at by for from in of on or the to with".split())
STOP = set("the a an of in on for and or to with by from system systems device devices model kit set inc llc corp ltd co".split())


def download(dl):
    for name in ("510k", "pma", "recall"):
        os.makedirs(os.path.join(dl, name), exist_ok=True)
        url, z = f"https://download.open.fda.gov/device/{name}/device-{name}-0001-of-0001.json.zip", os.path.join(dl, name + ".zip")
        for attempt in range(6):
            try:
                urllib.request.urlretrieve(url, z)
                zipfile.ZipFile(z).extractall(os.path.join(dl, name))
                os.remove(z)
                print(name, "downloaded", flush=True)
                break
            except Exception as e:  # noqa: BLE001   (the FDA answers 429 when files are asked for too quickly)
                print("  hiccup", name, str(e)[:80], flush=True)
                time.sleep(90)
        else:
            sys.exit("the FDA download kept failing; try again later")
        time.sleep(60)


def load(dl, name):
    return json.load(open(glob.glob(os.path.join(dl, name, "*.json"))[0], encoding="utf-8"))["results"]


def clean(t):
    return re.sub(r"\s+", " ", t or "").strip()


def no_contacts(t):
    """Recall letters quote phone numbers and email addresses; leave those on FDA.gov."""
    t = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[email on the FDA record]", t)
    return re.sub(r"(\+?1[ .-]?)?\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b", "[phone on the FDA record]", t)


def nice(t):
    """Many device names are filed in capitals; make those Title Case and leave mixed-case names alone."""
    t = clean(t).strip(" .;,")
    letters = [c for c in t if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.8:
        return t
    return " ".join(w.lower() if i and w.lower() in SMALL else w if (re.search(r"\d", w) or len(w) <= 3) else w[0] + w[1:].lower() for i, w in enumerate(t.split(" ")))


def day(d):
    return d if re.match(r"^(19|20)\d\d-\d\d-\d\d$", d or "") else None


def related(rows):
    toks = {}
    for p in rows:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", (p["name"] + " " + (p["generic"] or "")).lower())) - STOP}
        t.add("f:" + p["field"])
        if p.get("code"):
            t.add("c:" + p["code"])
        toks[p["id"]] = t
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(rows)
    weight = {t: math.log(n / len(ids)) * (2.0 if t[0] == "w" else 1.0 if t[0] == "c" else 0.3) for t, ids in index.items() if 1 < len(ids) <= 300}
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


def build(dl, out):
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    rows, panel_of, generic_of = [], {}, {}
    cls = lambda o: {"1": "c1", "2": "c2", "3": "c3"}.get(str((o or {}).get("device_class") or ""))
    cls_txt = {"c1": "Class I", "c2": "Class II", "c3": "Class III"}

    k510 = load(dl, "510k")
    for r in k510:   # what each product code is, learned from the clearances, to shelve recalls that carry only a code
        code = r.get("product_code")
        if code and r.get("advisory_committee_description") in SHELVES:
            panel_of.setdefault(code, r["advisory_committee_description"])
            generic_of.setdefault(code, (r.get("openfda") or {}).get("device_name"))
    for r in k510:
        d, num = day(r.get("decision_date")), re.sub(r"[^A-Za-z0-9]", "", r.get("k_number") or "")
        if not d or d < "2005-01-01" or not num or not clean(r.get("device_name")) or not (r.get("decision_code") or "").startswith(("SE", "DEN")):
            continue
        o, denovo = r.get("openfda") or {}, (r.get("decision_code") or "").startswith("DEN")
        c = cls(o)
        generic = clean(o.get("device_name"))
        waited = None
        if day(r.get("date_received")):
            waited = (datetime.date.fromisoformat(d) - datetime.date.fromisoformat(r["date_received"])).days
        points = [x for x in [
            ("What kind of device: " + generic) if generic else None,
            f"FDA decision: {'granted as a new kind of device (De Novo)' if denovo else 'cleared as substantially equivalent to a device already on the market'}, {datetime.date.fromisoformat(d).strftime('%B %-d, %Y')}",
            (f"Review took {waited} days") if waited and 0 < waited < 4000 else None,
            ("Risk class: " + cls_txt[c]) if c else None,
            ("Reviewed by the FDA's " + r["advisory_committee_description"] + " panel") if r.get("advisory_committee_description") in SHELVES else None,
            ("Company location: " + ", ".join(x for x in [clean(r.get("city")).title(), r.get("state") or r.get("country_code")] if x)) if r.get("city") else None,
        ] if x]
        rows.append({"id": "FDK" + num, "name": nice(r["device_name"])[:180], "generic": generic, "code": r.get("product_code"),
                     "field": SHELVES.get(r.get("advisory_committee_description"), ("other",))[0], "types": [("denovo" if denovo else "cleared")] + ([c] if c else []),
                     "owner": clean(r.get("applicant")) or None, "date": d, "abstract": None, "points": points, "num": num,
                     "evidence": f"{'De Novo' if denovo else '510(k) clearance'} {num}" + (f" · {cls_txt[c]}" if c else ""),
                     "link": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/{'denovo' if denovo else 'pmn'}.cfm?ID={num}",
                     "score": 4.5 + (1.5 if denovo else 0) + (1 if c == "c3" else 0) + (1.5 if d >= "2023" else 0.7 if d >= "2018" else 0)})
    del k510

    for r in load(dl, "pma"):
        d, num = day(r.get("decision_date")), re.sub(r"[^A-Za-z0-9]", "", r.get("pma_number") or "")
        if r.get("supplement_number") or not d or not num or not clean(r.get("trade_name")):
            continue
        o = r.get("openfda") or {}
        generic = clean(r.get("generic_name")) or clean(o.get("device_name"))
        points = [x for x in [
            ("What kind of device: " + generic) if generic else None,
            f"FDA decision: approved after a full review of safety and effectiveness, {datetime.date.fromisoformat(d).strftime('%B %-d, %Y')}",
            "Risk class: Class III (the highest-risk group, which needs approval rather than clearance)",
            ("Reviewed by the FDA's " + r["advisory_committee_description"] + " panel") if r.get("advisory_committee_description") in SHELVES else None,
            ("Company location: " + ", ".join(x for x in [clean(r.get("city")).title(), r.get("state")] if x)) if r.get("city") else None,
        ] if x]
        rows.append({"id": "FDP" + num, "name": nice(r["trade_name"])[:180], "generic": generic, "code": r.get("product_code"),
                     "field": SHELVES.get(r.get("advisory_committee_description"), ("other",))[0], "types": ["approved", "c3"],
                     "owner": clean(r.get("applicant")) or None, "date": d, "abstract": clean(r.get("ao_statement"))[:2500] or None, "points": points, "num": num,
                     "evidence": f"Premarket approval {num} · Class III", "link": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpma/pma.cfm?id={num}",
                     "score": 7.5 + (1.5 if d >= "2018" else 0.5 if d >= "2005" else 0)})

    for r in load(dl, "recall"):
        d, num = day(r.get("event_date_posted")) or day(r.get("event_date_initiated")), re.sub(r"[^0-9]", "", str(r.get("cfres_id") or ""))
        is_open = (r.get("recall_status") or "").startswith("Open")
        desc = clean(r.get("product_description"))
        if not num or not d or len(desc) < 6 or not (d >= "2013-01-01" or is_open):
            continue
        o, code = r.get("openfda") or {}, r.get("product_code")
        panel = o.get("medical_specialty_description") if o.get("medical_specialty_description") in SHELVES else panel_of.get(code)
        generic = clean(o.get("device_name")) or clean(generic_of.get(code))
        c = cls(o)
        name = re.split(r"(?<=[a-z0-9\)])[.;] |, (?:Model|REF|Ref|Catalog|Part|Product|Rx|UDI|Lot|Item)\b| - Product Usage| Product Usage", desc)[0]
        name = name[:150].rsplit(" ", 1)[0] if len(name) > 150 else name
        reason = clean(r.get("reason_for_recall"))
        points = [x for x in [
            ("Why it was recalled: " + reason[:600]) if reason else None,
            ("Cause, as the FDA filed it: " + clean(r.get("root_cause_description"))) if r.get("root_cause_description") else None,
            ("How many: " + clean(r.get("product_quantity"))[:160]) if r.get("product_quantity") else None,
            ("Where it was sold: " + clean(r.get("distribution_pattern"))[:300]) if r.get("distribution_pattern") else None,
            f"Recall status: {'open' if is_open else 'closed'}" + (f"; started {datetime.date.fromisoformat(r['event_date_initiated']).strftime('%B %-d, %Y')}" if day(r.get("event_date_initiated")) else ""),
            ("What kind of device: " + generic) if generic else None,
        ] if x]
        rows.append({"id": "FDR" + num, "name": "Recall: " + nice(name)[:170], "generic": generic, "code": code,
                     "field": SHELVES.get(panel, ("other",))[0], "types": ["recall"] + (["open"] if is_open else []) + ([c] if c else []),
                     "owner": clean(r.get("recalling_firm")) or None, "date": d, "abstract": ("What the company did: " + no_contacts(clean(r.get("action")))[:2500]) if r.get("action") else None,
                     "points": points, "num": r.get("product_res_number") or num, "title": desc[:400],
                     "evidence": f"Device recall {r.get('product_res_number') or num} · {'open' if is_open else 'closed'}",
                     "link": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRes/res.cfm?ID={num}",
                     "score": 5 + (2 if is_open else 0) + (1.5 if d >= "2024" else 0.5 if d >= "2020" else 0)})

    seen, uniq = set(), []
    for p in rows:
        if p["id"] not in seen:
            seen.add(p["id"])
            p["score"] = round(min(10, p["score"] + int(re.sub(r"\D", "", p["id"]) or 0) % 100 / 100), 1)
            uniq.append(p)
    rows = uniq
    rows.sort(key=lambda p: (ORDER.index(p["field"]), -p["score"], p["id"]))
    rel = related(rows)
    for i, p in enumerate(rows):
        p["chunk"] = i // DETAIL_CHUNK
        p["topic"] = "y" + p["date"][:4]

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["name"], p["field"], p["types"], p["score"], None, None, "u", 0, p["chunk"],
                                                 1, 0, "c" if p["owner"] else None, p["topic"]]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], (p.get("title") or p["name"])[:200] + " " + (p["generic"] or "") + " " + str(p["num"]), p["owner"]]) for p in rows) + "\n]\n")
    years = sorted({p["topic"] for p in rows})
    gz("subcats.json", dumps({y: y[1:] for y in years} | {y[:4]: y[1:4] + "0s" for y in years}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            chunk[p["id"]] = {"title": p.get("title") or p["generic"] or p["name"], "owner": p["owner"], "abstract": p["abstract"], "summary": None,
                              "points": p["points"], "inventors": [], "cpc": [], "related": rel.get(p["id"], []), "link": p["link"], "pmc": None,
                              "published": p["date"], "evidence": p["evidence"], "license": None}
        gz(f"detail-{c}.json", dumps(chunk))
    owners, ofield, today = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(list)
    for p in sorted(rows, key=lambda p: -p["score"]):
        if p["owner"]:
            owners[p["owner"]] += 1
            ofield[p["owner"]][p["field"]] += 1
        if len(today[p["date"][5:]]) < 12:
            today[p["date"][5:]].append(p["id"])
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "fda",
        "total": len(rows), "with_drawing": 0, "with_summary": len(rows), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": LABELS[k], "n": sum(1 for p in rows if p["field"] == k)} for k in ORDER],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in rows if k in p["types"])} for k, v in TYPES.items()],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "government": [],
                   "company": [{"name": n, "n": c, "field": ofield[n].most_common(1)[0][0]} for n, c in owners.most_common(40)]},
        "owner_counts": {"company": len(owners)},
        "on_this_day": dict(today),
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{len(rows)} records, {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB, newest {max(p['date'] for p in rows)}")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  types:", [(c["label"], c["n"]) for c in meta["careers"]])


if __name__ == "__main__":
    if sys.argv[1] == "download":
        download(sys.argv[2])
    else:
        build(sys.argv[2], sys.argv[3])
