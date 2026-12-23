#!/usr/bin/env python3
"""
BUILD THE BUSH MEDICINE LIBRARY in the same shape as the patent data, so the same page shows it.
Research on traditional plant medicine: bush medicine, ethnobotany, folk remedies and traditional healers.
Source: the OpenAlex index of scholarly papers (free, no key). No AI: titles and abstracts are the papers' own.
Only open-access papers in English with an abstract are included.

  collect:  python3 tools/build_bush.py collect WORKS.jsonl
  build:    python3 -I tools/build_bush.py build WORKS.jsonl OUT_DIR
  upload:   bash tools/upload_lib.sh OUT_DIR bush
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

API = "https://api.openalex.org/works"
SELECT = "id,title,publication_date,doi,cited_by_count,primary_location,authorships,abstract_inverted_index"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
DETAIL_CHUNK, RELATED, MAX_ROWS = 400, 8, 60000
# Each search returns its most-cited papers first; without an API key OpenAlex serves the first 10,000 of a search.
SEARCHES = ['title_and_abstract.search:"bush medicine"', 'title_and_abstract.search:"bush medicines"', "title_and_abstract.search:ethnobotanical",
            "title_and_abstract.search:ethnomedicinal", "title_and_abstract.search:ethnopharmacological", 'title_and_abstract.search:"traditional healers"',
            'title_and_abstract.search:"folk medicine"', 'title_and_abstract.search:"herbal remedies"', 'title.search:"medicinal plants"',
            'title.search:"traditional medicine"', "title_and_abstract.search:Aboriginal medicinal plants", "title_and_abstract.search:Caribbean medicinal plants",
            'title_and_abstract.search:"traditional knowledge" medicinal']

REGIONS = [   # (key, label, places)
    ("caribbean", "Caribbean", "caribbean jamaica jamaican trinidad tobago bahamas bahamian bahama abaco barbados haiti haitian cuba cuban dominica dominican guyana guyanese suriname belize "
                               "belizean grenada antigua montserrat martinique guadeloupe|puerto rico|st lucia|saint lucia|st vincent|virgin islands|west indies|french guiana"),
    ("australia", "Australia & the Pacific", "australia australian aboriginal aborigines torres maori polynesia polynesian melanesia micronesia fiji fijian samoa samoan tonga tongan "
                                             "vanuatu hawaii hawaiian|new zealand|papua new guinea|pacific islands|solomon islands|new caledonia|northern territory"),
    ("africa", "Africa", "africa african nigeria nigerian ethiopia ethiopian kenya kenyan ghana ghanaian uganda ugandan tanzania tanzanian cameroon cameroonian zimbabwe zambia "
                         "malawi mozambique madagascar morocco moroccan algeria algerian tunisia egypt egyptian sudan senegal mali benin togo rwanda burundi congo angola namibia "
                         "botswana lesotho eswatini swaziland somalia eritrea gabon niger chad liberia guinea gambia mauritius zulu xhosa yoruba maasai|south africa|burkina faso|"
                         "ivory coast|sierra leone|cote d'ivoire"),
    ("southasia", "India & South Asia", "india indian pakistan pakistani bangladesh bangladeshi nepal nepalese nepali bhutan himalaya himalayan ayurveda ayurvedic siddha unani "
                                        "kashmir punjab kerala assam|sri lanka|tamil nadu|western ghats|uttarakhand"),
    ("eastasia", "East & Southeast Asia", "china chinese japan japanese kampo korea korean taiwan vietnam vietnamese thailand thai laos cambodia myanmar malaysia malaysian "
                                          "indonesia indonesian philippines philippine filipino borneo tibet tibetan mongolia mongolian yunnan|hong kong|traditional chinese medicine"),
    ("latin", "Latin America", "brazil brazilian amazon amazonian mexico mexican peru peruvian colombia colombian ecuador ecuadorian bolivia bolivian argentina argentine chile "
                               "chilean venezuela paraguay uruguay guatemala guatemalan honduras nicaragua panama maya mayan andes andean quechua|costa rica|el salvador"),
    ("northamerica", "North America", "canada canadian cherokee navajo ojibwe cree inuit alaska appalachia appalachian|united states|native american|first nations|american indian"),
    ("mideast", "Middle East & Central Asia", "iran iranian persian turkey turkish anatolia iraq syria jordan jordanian lebanon lebanese israel palestine palestinian yemen oman "
                                              "kuwait arab arabian bedouin afghanistan uzbekistan kazakhstan kyrgyzstan tajikistan caucasus georgia armenia azerbaijan|saudi arabia"),
    ("europe", "Europe", "europe european italy italian spain spanish portugal portuguese greece greek balkan balkans serbia bosnia albania romania bulgaria poland polish "
                         "ukraine russia russian estonia hungary croatia sardinia sicily mediterranean france germany ireland scotland|united kingdom"),
]
USES = [   # the page's "careers" slot: (key, label, words)
    ("infection", "Infections & germs", r"antimicrobial|antibacterial|antifungal|antiviral|infection|bacteria|tubercul|\bhiv\b|covid"),
    ("fever", "Fever & malaria", r"malaria|antimalarial|antiplasmodial|\bfever|dengue"),
    ("skin", "Skin & wounds", r"wound|skin|dermat|burns?\b|eczema|\bsores?\b"),
    ("pain", "Pain & swelling", r"\bpain|analgesic|anti-inflammatory|inflammation|arthritis|rheumat|headache"),
    ("stomach", "Stomach & digestion", r"diarrh|dysentery|stomach|gastro|digestive|ulcer|constipation|intestinal worms|anthelmintic"),
    ("diabetes", "Diabetes & blood sugar", r"diabet|hypoglyc|blood sugar|antidiabetic"),
    ("heart", "Heart & blood pressure", r"hypertension|blood pressure|cardiovascular|heart disease|cholesterol"),
    ("breathing", "Coughs, colds & breathing", r"cough|asthma|respiratory|bronchitis|common cold|\bflu\b|influenza"),
    ("women", "Pregnancy & women's health", r"pregnan|childbirth|menstru|fertility|gynaecolog|gynecolog|lactation|postpartum|maternal"),
    ("cancer", "Cancer", r"cancer|anticancer|tumou?r|cytotoxic"),
    ("mind", "Nerves, sleep & mood", r"anxiety|depress|epilep|insomnia|mental|sedative|neuro"),
    ("bites", "Snakebite & stings", r"snakebite|snake bite|antivenom|scorpion|\bstings?\b|venom"),
    ("animals", "Animal care", r"ethnoveterinary|livestock|veterinary|cattle|poultry"),
    ("survey", "Plant surveys with local healers", r"ethnobotanical (survey|study|studies|investigation|knowledge)|informants?\b|traditional healers|interviews? "),
    ("safety", "Safety & side effects", r"toxicity|toxic\b|adverse|side effects|herb-drug|safety"),
]
USES = [(k, label, re.compile(w)) for k, label, w in USES]
STOP = set("the a an of in on for and or to with by from at as is are was were be been this that these those study studies analysis used use "
           "effect effects using based results new its their plants plant medicinal medicine traditional review".split())


def get(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  hiccup", str(e)[:80], flush=True)
            time.sleep(15 * (attempt + 1))
    sys.exit("OpenAlex kept failing; try again later")


def collect(path):
    seen, n = set(), 0
    with open(path, "w", encoding="utf-8") as f:
        for i, search in enumerate(SEARCHES):
            page, got = 1, 0
            while page and page <= 50:
                d = get(API + "?" + urllib.parse.urlencode({"filter": search + ",open_access.is_oa:true,has_abstract:true,language:en", "per-page": 200,
                                                            "sort": "cited_by_count:desc", "select": SELECT, "page": page}))
                for w in d.get("results", []):
                    if w.get("id") not in seen:
                        seen.add(w.get("id"))
                        w["bush"] = i < 2   # the paper itself says "bush medicine"
                        f.write(json.dumps(w, ensure_ascii=False) + "\n")
                        got += 1
                page = page + 1 if len(d.get("results", [])) == 200 else None
                time.sleep(0.3)
            n += got
            print(f"{search}: {got:,} new", flush=True)
    print("collected", n)


def abstract(inv):
    if not inv:
        return ""
    words = sorted((pos, w) for w, ps in inv.items() for pos in ps)
    return re.sub(r"^(Abstract|ABSTRACT)[:.\s]+", "", " ".join(w for _, w in words))[:6000]


def clean(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t or "")).strip()


PLACES = []   # (regex, region key, place as written)
for key, _label, places in REGIONS:
    singles, *phrases = places.split("|")
    for place in singles.split() + phrases:
        PLACES.append((re.compile(r"\b" + re.escape(place) + r"\b"), key, place))


def region(title, ab):
    """The place named first in the title; failing that, the region named most in the abstract."""
    first = min(((m.start(), key, place) for rx, key, place in PLACES for m in [rx.search(title)] if m), default=None)
    if first:
        return first[1], first[2]
    counts, where = collections.Counter(), {}
    for rx, key, place in PLACES:
        c = len(rx.findall(ab))
        if c:
            counts[key] += c
            where.setdefault(key, place)
    if counts:
        key = counts.most_common(1)[0][0]
        return key, where[key]
    return "world", None


def related(papers):
    toks = {}
    for p in papers:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", p["title"].lower())) - STOP}
        t.add("f:" + p["field"])
        toks[p["id"]] = t
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(papers)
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
    papers, seen = [], set()
    for line in open(path, encoding="utf-8"):
        w = json.loads(line)
        title, ab = clean(w.get("title")), clean(abstract(w.get("abstract_inverted_index")))
        wid, date = (w.get("id") or "").rsplit("/", 1)[-1], w.get("publication_date") or ""
        if not re.match(r"^W\d+$", wid) or wid in seen or len(title) < 12 or len(ab) < 200 or not re.match(r"^\d{4}-\d\d-\d\d$", date):
            continue
        seen.add(wid)
        low = (title + " " + ab).lower()
        if not re.search(r"ethnobotan|ethnomedic|ethnopharmac|ethnoveterin|medicinal plant|medicinal herb|herbal|traditional medicine|traditional healer|folk medicine|"
                         r"bush medicine|traditional remed|plant remed|phytotherap|traditional use|traditionally used|indigenous knowledge|traditional knowledge", low):
            continue
        field, place = region(title.lower(), ab.lower())
        uses = [k for k, _, rx in USES if rx.search(low)][:5]
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        authors = [a["author"]["display_name"] for a in (w.get("authorships") or []) if (a.get("author") or {}).get("display_name")]
        cites = w.get("cited_by_count") or 0
        papers.append({"id": "WB" + wid[1:], "title": title[:400], "abstract": ab, "date": date, "field": field, "uses": uses, "place": place,
                       "journal": src.get("display_name"), "authors": authors, "link": w.get("doi") or loc.get("landing_page_url"), "license": loc.get("license"),
                       "cites": cites, "bush": bool(w.get("bush")),
                       "score": round(min(10, 2.5 + min(4, math.log10(cites + 1) * 1.6) + (3 if w.get("bush") else 0) + (0.8 if field != "world" else 0)
                                          + (0.8 if date >= "2018" else 0) + int(wid[1:]) % 100 / 100), 1)})
    if not papers:
        sys.exit("no papers to build from")
    collected = len(papers)
    papers.sort(key=lambda p: -p["score"])
    papers = papers[:MAX_ROWS]
    labels = {k: v for k, v, _ in REGIONS} | {"world": "Worldwide & Lab Studies"}
    papers.sort(key=lambda p: (list(labels).index(p["field"]), -p["score"], p["id"]))
    rel = related(papers)
    places = {}
    for i, p in enumerate(papers):
        p["chunk"] = i // DETAIL_CHUNK
        if p["place"]:
            p["topic"] = places.setdefault(p["place"], f"t{len(places):03d}")

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["title"][:200], p["field"], p["uses"], p["score"], None, None, "u", 0, p["chunk"],
                                                 1, 0, "i" if p["journal"] else None, p.get("topic")]) for p in papers) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"] + " " + " ".join(p["authors"][:3]), p["journal"]]) for p in papers) + "\n]\n")
    gz("subcats.json", dumps({k: " ".join(w.capitalize() for w in place.split()) for place, k in places.items()}))
    for c in range(papers[-1]["chunk"] + 1):
        chunk = {}
        for p in papers[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            a = p["authors"]
            points = [x for x in [("Published in: " + p["journal"]) if p["journal"] else None, f"Cited by {p['cites']:,} other papers" if p["cites"] else None,
                                  "Uses the words “bush medicine”" if p["bush"] else None] if x]
            chunk[p["id"]] = {"title": p["title"], "owner": p["journal"], "abstract": p["abstract"], "summary": None, "points": points,
                              "inventors": a[:12] + ([f"and {len(a) - 12} more"] if len(a) > 12 else []), "cpc": [], "related": rel.get(p["id"], []),
                              "link": p["link"], "pmc": None, "published": p["date"], "evidence": None, "license": p["license"]}
        gz(f"detail-{c}.json", dumps(chunk))
    owners, ofield = collections.Counter(), collections.defaultdict(collections.Counter)
    for p in papers:
        if p["journal"]:
            owners[p["journal"]] += 1
            ofield[p["journal"]][p["field"]] += 1
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": "bush",
        "total": len(papers), "with_drawing": 0, "with_summary": len(papers), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in papers if p["field"] == k)} for k, v in labels.items()],
        "careers": [{"key": k, "label": label, "group": "What it is used for", "n": sum(1 for p in papers if k in p["uses"])} for k, label, _ in USES],
        "famous": [], "stories": [],
        "owners": {"university": [], "government": [], "company": [],
                   "institute": [{"name": n, "n": c, "field": ofield[n].most_common(1)[0][0]} for n, c in owners.most_common(40)]},
        "owner_counts": {"institute": len(owners)},
        "on_this_day": {},
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{collected} collected, {len(papers)} kept, {papers[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB, "
          f"{sum(p['bush'] for p in papers)} say 'bush medicine', years {min(p['date'] for p in papers)[:4]} to {max(p['date'] for p in papers)[:4]}")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")
    print("  uses:", [(c["label"], c["n"]) for c in meta["careers"]])


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(sys.argv[2])
    else:
        build(sys.argv[2], sys.argv[3])
