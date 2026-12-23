#!/usr/bin/env python3
"""
BUILD THE INTEL LIBRARY (declassified US intelligence records) in the same shape as the patent data, so the
same page shows it. No AI is used anywhere: titles, dates and notes are the originals, and the shelves,
record types and decades come from simple rules over each record's own labels.

Inputs
  ITEMS.jsonl   one Internet Archive item per line (tools/intel_collect.py): the Archive's public copy of the
                CIA's releases (collection "cia-collection")
  CIA_HTML/     saved public cia.gov pages (tools/intel_cia_pages.py): museum artifacts, exhibits, stories,
                publications. Optional.
Output  OUT/meta.json, patents.json.gz, search.json.gz, subcats.json.gz, detail-<n>.json.gz
        (uploaded to Cloudflare R2 under intel/ by tools/upload_lib.sh)

Usage: python3 -I tools/build_intel.py OUT_DIR ITEMS.jsonl [CIA_HTML_DIR]
"""
import collections
import datetime
import glob
import gzip
import hashlib
import html
import json
import math
import os
import re
import sys
import time
import urllib.parse

DETAIL_CHUNK, RELATED, MAX_ROWS = 400, 8, 120000

# Shelves ("fields" in the page). Order matters: the first rule that matches wins.
FIELDS = {
    "museum": "Spy Gear & Museum Pieces",
    "stories": "CIA Stories & Histories",
    "strange": "Psychic, Mind-Control & UFO Files",
    "ww2": "World War II & the OSS",
    "briefs": "Daily Briefs & Bulletins",
    "soviet": "Soviet Union & Eastern Europe",
    "asia": "China, Korea & Vietnam",
    "americas": "Cuba & Latin America",
    "mideast": "Middle East & Africa",
    "europe": "Western Europe",
    "science": "Science, Weapons & Spy Planes",
    "press": "The CIA in the Press",
    "agency": "Inside the Agency",
    "other": "Everything Else",
}
# Record types (the page's "careers" slot): key -> (label, group)
TYPES = {
    "memo": ("Memos", "Paperwork"), "letter": ("Letters", "Paperwork"), "form": ("Forms", "Paperwork"),
    "rule": ("Regulations & Notices", "Paperwork"), "minutes": ("Minutes & Notes", "Paperwork"),
    "list": ("Lists & Outlines", "Paperwork"), "contract": ("Contracts & Requests", "Paperwork"),
    "report": ("Reports & Studies", "Intelligence"), "bulletin": ("Daily Bulletins", "Intelligence"),
    "brief": ("Briefings & Summaries", "Intelligence"), "cable": ("Cables & Telegrams", "Intelligence"),
    "bio": ("Biographies", "Intelligence"), "chart": ("Maps & Charts", "Intelligence"),
    "casefile": ("Case Files", "Intelligence"),
    "press": ("News Clippings", "Public"), "artifact": ("Museum Artifacts", "Public"),
    "exhibit": ("Exhibits", "Public"), "story": ("Stories", "Public"), "book": ("Books & Booklets", "Public"),
    "misc": ("Other Records", "Paperwork"),
}
SUBJECT_TYPE = {
    "MEMO": "memo", "MF": "memo", "MFR": "memo", "LETTER": "letter", "FORM": "form", "REGULATION": "rule", "NOTICE": "rule",
    "MIN": "minutes", "NOTES": "minutes", "LIST": "list", "OUTLINE": "list", "CONT": "contract", "REQ": "contract",
    "REPORT": "report", "PERRPT": "report", "STUDY": "report", "IR": "report", "IM": "report", "NIE": "report", "SNIE": "report",
    "SUMMARY": "brief", "BRIEF": "brief", "Briefing": "brief", "CABLE": "cable", "TELEGRAM": "cable", "Cable": "cable",
    "BIO": "bio", "CHART": "chart", "MAP": "chart", "NSPR": "press", "OPEN SOURCE": "press", "MAGAZINE": "press", "TRANS": "brief",
    "Intelligence Bulletin": "bulletin", "Central Intelligence Bulletin": "bulletin", "Current Intelligence Bulletin": "bulletin",
    "Daily summary": "bulletin", "Daily digest": "bulletin",
}
KEYWORDS = [   # shelf by words in the title, checked in this order
    ("strange", r"\b(STAR ?GATE|GRILL FLAME|SUN STREAK|CENTER LANE|REMOTE VIEW\w*|PSYCHO\w*|PARAPSYCH\w*|PSI\b|ESP\b|MK-?ULTRA|BLUEBIRD|ARTICHOKE|LSD|HYPNO\w*|UFO\w*|FLYING SAUCERS?|UNIDENTIFIED FLYING)"),
    ("science", r"\b(MISSILE\w*|NUCLEAR|ATOMIC|REACTOR\w*|URANIUM|PLUTONIUM|SATELLITE\w*|SPUTNIK|ROCKET\w*|SPACE|U-2|OXCART|A-12|CORONA|RECONNAISSANCE|PHOTO\w* INTERPRET\w*|NPIC|SCIENTIFIC|ELECTRONIC\w*|COMPUTER\w*|RADAR|AIRCRAFT|SUBMARINE\w*|BIOLOGICAL WARFARE|CHEMICAL WARFARE|LASER\w*)"),
    ("soviet", r"\b(SOVIET\w*|USSR|U\.S\.S\.R\.?|RUSSIA\w*|MOSCOW|KREMLIN|KHRUSHCHEV|STALIN\w*|BREZHNEV|GORBACHEV|KGB|WARSAW PACT|EAST GERMAN\w*|POLAND|POLISH|HUNGAR\w*|CZECH\w*|ROMANIA\w*|RUMANIA\w*|BULGARIA\w*|YUGOSLAV\w*|ALBANIA\w*|UKRAIN\w*|BALTIC|SATELLITE COUNTR\w*|BLOC|COMMUNIS\w* PART\w*|BERLIN)"),
    ("asia", r"\b(CHINA|CHINESE|PEKING|PEIPING|MAO\b|TAIWAN|FORMOSA|KOREA\w*|VIETNAM\w*|VIET ?CONG|HANOI|SAIGON|INDOCHINA|LAOS|LAOTIAN|CAMBODIA\w*|JAPAN\w*|TOKYO|INDONESIA\w*|PHILIPPINE\w*|THAI\w*|BURMA|INDIA\w*|PAKISTAN\w*|TIBET\w*|AFGHAN\w*|FAR EAST|SOUTHEAST ASIA)"),
    ("americas", r"\b(CUBA\w*|CASTRO|HAVANA|BAY OF PIGS|CHILE\w*|PINOCHET|ALLENDE|GUATEMALA\w*|NICARAGUA\w*|SANDINISTA\w*|EL SALVADOR|ARGENTIN\w*|BRAZIL\w*|MEXIC\w*|PANAMA\w*|VENEZUELA\w*|COLOMBIA\w*|BOLIVIA\w*|PERU\w*|DOMINICAN|HAITI\w*|LATIN AMERICA\w*|CENTRAL AMERICA\w*|SOUTH AMERICA\w*)"),
    ("mideast", r"\b(IRAN\w*|IRAQ\w*|ISRAEL\w*|ARAB\w*|EGYPT\w*|NASSER|SUEZ|SYRIA\w*|LEBAN\w*|JORDAN\w*|SAUDI|KUWAIT|LIBYA\w*|QADHAFI|PALESTIN\w*|PERSIAN GULF|MIDDLE EAST|NEAR EAST|AFRICA\w*|CONGO\w*|ANGOLA\w*|ETHIOPIA\w*|NIGERIA\w*|ALGERIA\w*|TURKEY|TURKISH|OPEC|OIL)"),
    ("europe", r"\b(FRANCE|FRENCH|GERMAN\w*|ITAL\w*|BRITAIN|BRITISH|UNITED KINGDOM|SPAIN|SPANISH|PORTUG\w*|GREECE|GREEK|CYPRUS|NATO|WESTERN EUROPE\w*|SCANDINAVIA\w*|SWED\w*|NORW\w*|FINLAND|FINNISH|AUSTRIA\w*|SWISS|SWITZERLAND|NETHERLANDS|DUTCH|BELGI\w*)"),
    ("press", r"\b(NEW YORK TIMES|WASHINGTON POST|NEWSWEEK|TIME MAGAZINE|ARTICLE|EDITORIAL|PRESS|NEWSPAPER\w*|COLUMN|RADIO|TV|TELEVISION|BROADCAST\w*|INTERVIEW\w*|JOURNALIST\w*|REPORTER\w*)"),
    ("agency", r"\b(PERSONNEL|TRAINING|BUDGET\w*|SECURITY|OFFICE OF|DIRECTOR\w*|DCI|DDCI|EMPLOYEE\w*|REGULATION\w*|ADMINISTRATI\w*|LOGISTICS|RECORDS|CLASSIFICATION|DECLASSIF\w*|FOIA|CONGRESS\w*|SENATE|COMMITTEE\w*|LEGISLATI\w*|PAY|TRAVEL|BUILDING|HEADQUARTERS|STAFF|MEETING|AGENDA|SCHEDULE|CALENDAR|INVITATION|APPOINTMENT\w*)"),
]
KEYWORDS = [(k, re.compile(rx)) for k, rx in KEYWORDS]
SMALL = set("a an and as at by for from in of on or the to with vs via".split())
KEEP_CAPS = set("CIA OSS USSR US USA UK UN NATO KGB FBI NSA DCI DDCI NSC UFO UFOS LSD SALT ICBM NIE SNIE OPEC FOIA PRC GDR FRG DOD USAF NPIC OCI ORE ORR OSI II III IV VI VII VIII IX XI XII U-2 A-12 MKULTRA STARGATE".split())
STOP = set("the a an of in on for and or to with by from at as is are was were be this that its their report memo memorandum letter "
           "subject re regarding concerning file files vol volume part no number general records cia central intelligence agency".split())


def nice(title):
    """ALL-CAPS archive titles read as shouting; make them Title Case, keeping known abbreviations."""
    t = re.sub(r"\s+", " ", title or "").strip(" .;:-")
    letters = [c for c in t if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.8:
        return t
    out = []
    for i, w in enumerate(t.split(" ")):
        core = re.sub(r"[^A-Za-z0-9-]", "", w)
        if core.upper() in KEEP_CAPS or (re.search(r"\d", core) and len(core) > 3):
            out.append(w.upper())
        elif i and core.lower() in SMALL:
            out.append(w.lower())
        else:
            out.append(re.sub(r"[A-Za-z][A-Za-z']*", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), w))
    return " ".join(out)


def as_list(v):
    return [] if v is None else v if isinstance(v, list) else [v]


def rid(key):
    return "Z" + hashlib.md5(key.encode("utf-8")).hexdigest()[:11]


def ia_records(path):
    """One record per document. Scanned name files that the Archive holds page-bundle by page-bundle are folded into one record per file."""
    files = collections.OrderedDict()
    for line in open(path, encoding="utf-8"):
        try:
            it = json.loads(line)
        except ValueError:
            continue
        ident, title = it.get("identifier"), re.sub(r"\s+", " ", str(it.get("title") or "")).strip()
        if not ident or not title:
            continue
        subj, cols = set(as_list(it.get("subject"))), set(as_list(it.get("collection")))
        ww2 = bool(cols & {"nwcda", "office-strategic-services"}) or "Nazi War Crimes Disclosure Act" in subj
        m = re.match(r"^(.*?)[_ ](\d{3,4})$", title) if ww2 else None
        key = ("f:" + m.group(1).strip().upper()) if m else ("i:" + ident)
        g = files.get(key)
        if g is None:
            g = files[key] = {"key": key, "ident": ident, "title": m.group(1).strip() if m else title, "parts": 0, "downloads": 0,
                              "subj": subj, "cols": cols, "date": None, "desc": None, "pages": 0, "creator": None, "ww2": ww2, "grouped": bool(m)}
        g["parts"] += 1
        g["downloads"] += it.get("downloads") or 0
        if m and ident < g["ident"]:
            g["ident"] = ident
        d = str(it.get("date") or "")[:10]
        if re.match(r"^(19[0-9]{2}|20[0-2][0-9])-\d{2}-\d{2}$", d) and (g["date"] is None or d < g["date"]):
            g["date"] = d
        try:
            g["pages"] += int(it.get("imagecount") or 0)
        except (TypeError, ValueError):
            pass
        desc = it.get("description")
        desc = " ".join(desc) if isinstance(desc, list) else (desc or "")
        desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(desc))).strip()
        if not g["desc"] and desc and desc.upper() != title.upper() and not desc.startswith("Document number"):
            g["desc"] = desc[:1500]
        c = it.get("creator")
        g["creator"] = g["creator"] or (c if isinstance(c, str) else ", ".join(as_list(c)[:4]))
    out = []
    for g in files.values():
        subj, cols, raw = g["subj"], g["cols"], g["title"]
        up = raw.upper()
        docno = re.search(r"(CIA-)?RDP\d{2}[A-Z0-9-]{10,}", g["ident"].upper() + " " + up)
        bulletin = bool(subj & {"Central Intelligence Bulletin", "Current Intelligence Bulletin", "Intelligence Bulletin", "Daily summary", "Daily digest"}) or "PRESIDENT'S DAILY BRIEF" in up
        # shelf
        if subj & {"STARGATE", "MKULTRA", "UFO", "UFOs"} or cols & {"stargatefiles", "mkultrafiles", "ufo-files"}:
            field = "strange"
        elif g["ww2"]:
            field = "ww2"
        elif bulletin:
            field = "briefs"
        else:
            field = next((k for k, rx in KEYWORDS if rx.search(up)), None)
            if not field:
                field = "asia" if subj & {"Korea", "Korean War"} else "americas" if subj & {"Chile", "Pinochet"} else "press" if subj & {"OPEN SOURCE", "NSPR"} else "agency" if "General CIA Records" in subj else "other"
        # record type
        types = []
        if g["grouped"]:
            types.append("casefile")
        if bulletin:
            types.append("bulletin")
        for s in subj:
            t = SUBJECT_TYPE.get(s)
            if t and t not in types:
                types.append(t)
        if not types:
            types = [next((t for rx, t in ((r"\bMEMO", "memo"), (r"\bLETTER", "letter"), (r"\bCABLE|TELEGRAM", "cable"), (r"\bREPORT|STUDY|ESTIMATE|ASSESSMENT", "report"),
                                            (r"\bBRIEF|SUMMARY", "brief"), (r"\bMINUTES|NOTES", "minutes"), (r"\bMAP|CHART", "chart")) if re.search(rx, up)), "misc")]
        # title people can read
        if bulletin and docno and re.fullmatch(r"(CENTRAL|CURRENT) INTELLIGENCE BULLETIN\s+(CIA-)?RDP[\w-]+", up):
            name = nice(up.split(" RDP")[0].replace(" CIA-", "")) + " " + docno.group(0).replace("CIA-", "")[-12:]
        elif g["grouped"]:
            name = nice(raw) + " (case file)"
        else:
            name = nice(re.sub(r"\s+((CIA-)?RDP[\w-]{10,}|DOC_\d{6,})(\.PDF)?$", "", raw, flags=re.I) or raw)
        dull = name.startswith("(Untitled)") or len(re.sub(r"[^A-Za-z]", "", name)) < 6 or name.lower() in ("cable", "memo", "letter", "note")
        keyed = field not in ("agency", "other") or any(rx.search(up) for k, rx in KEYWORDS if k == "agency")
        owner = ("Nazi War Crimes Disclosure Act files" if "nwcda" in cols or "Nazi War Crimes Disclosure Act" in subj else
                 "Office of Strategic Services records" if "office-strategic-services" in cols else
                 "STARGATE files" if "STARGATE" in subj or "stargatefiles" in cols else "MKULTRA files" if "mkultrafiles" in cols or "MKULTRA" in subj else
                 "UFO files" if "ufo-files" in cols else "Daily bulletins" if bulletin else
                 "CREST: General CIA Records" if "General CIA Records" in subj else "CREST (CIA Records Search Tool)" if subj & {"CREST", "CIA Records Search Tool"} else
                 "CIA releases, other")
        kind = TYPES[types[0]][0].rstrip("s") if types[0] != "misc" else "Record"
        bits = [kind] + ([f"{g['parts']} parts"] if g["parts"] > 1 else []) + ([f"{g['pages']} pages"] if g["pages"] > 1 else [])
        link = "https://archive.org/details/" + urllib.parse.quote(g["ident"])
        more = ("https://archive.org/search?query=" + urllib.parse.quote(f'title:"{raw}" AND collection:cia-collection')) if g["parts"] > 1 else None
        out.append({"id": rid(g["key"]), "name": name[:160], "title": raw[:300], "field": field, "types": types[:3], "date": g["date"], "owner": owner,
                    "desc": g["desc"], "source": g["creator"] or "Central Intelligence Agency", "evidence": " · ".join(bits), "link": link, "more": more,
                    "img": "https://archive.org/services/img/" + urllib.parse.quote(g["ident"]), "docno": docno.group(0) if docno else None,
                    "pop": g["downloads"] / max(1, g["parts"]), "quality": (2 if g["date"] else 0) + (1 if g["desc"] else 0) + (0 if bulletin and not g["date"] else 1) + (1 if len(name) > 18 else 0) + (1 if keyed else 0) - (4 if dull else 0)})
    return out


MONTHS = "January February March April May June July August September October November December".split()


def cia_pages(folder):
    out = []
    for f in sorted(glob.glob(os.path.join(folder, "*.html"))):
        t = open(f, encoding="utf-8", errors="replace").read()
        m = re.match(r"<!-- (\S+) -->", t)
        if not m:
            continue
        url = m.group(1)
        main = re.search(r"<main[^>]*>(.*?)</main>", t, re.S)
        body = main.group(1) if main else ""
        body = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", body, flags=re.S)
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
        title = html.unescape(re.sub(r"<[^>]+>", "", h1.group(1))).strip() if h1 else ""
        if not title:
            tt = re.search(r">([^<>]{4,140}) - CIA<", t)
            title = html.unescape(tt.group(1)).strip() if tt else ""
        if not title:
            continue
        cut = re.split(r"<h2[^>]*>\s*(?:EXPLORE MORE STORIES|Related Artifacts|Learn More|Additional Photos|Related Stories)", body, maxsplit=1)[0]
        ps = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", p))).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", cut, re.S)]
        ps = [p for p in ps if len(p) > 40]
        text = " ".join(ps)
        if len(text) > 1400:
            text = text[:1400].rsplit(". ", 1)[0] + "."
        img = re.search(r'<img[^>]+(?:data-src|src)="(/static/[^"]+\.(?:jpe?g|png|webp))"', body)
        date = None
        dm = re.search(r"\b(" + "|".join(MONTHS) + r") (\d{1,2}), ((?:19|20)\d{2})\b", re.sub(r"<[^>]+>", " ", body[:6000]))
        if "/stories/story/" in url and dm:
            date = f"{dm.group(3)}-{MONTHS.index(dm.group(1)) + 1:02d}-{int(dm.group(2)):02d}"
        if "/museum/artifact/" in url:
            field, typ, owner, kind = "museum", "artifact", "CIA Museum", "Museum artifact"
        elif "/museum/exhibit/" in url or "/museum/the-debrief/" in url or "/legacy/headquarters/" in url:
            field, typ, owner, kind = "museum", "exhibit", "CIA Museum", "Exhibit"
        elif "/resources/publications/" in url:
            field, typ, owner, kind = "stories", "book", "CIA publications", "Publication"
        else:
            field, typ, owner, kind = "stories", "story", "CIA newsroom stories", "Story"
        out.append({"id": rid("c:" + url), "name": title[:160], "title": title[:300], "field": field, "types": [typ], "date": date, "owner": owner,
                    "desc": text or None, "source": "Central Intelligence Agency (cia.gov)", "evidence": kind, "link": url, "more": None,
                    "img": ("https://www.cia.gov" + img.group(1)) if img else None, "docno": None, "pop": 0, "quality": 9, "public": True})
    return out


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
    out, items = sys.argv[1], sys.argv[2]
    pages_dir = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    docs = ia_records(items)
    pages = cia_pages(pages_dir) if pages_dir else []
    print(f"{len(docs)} archive records, {len(pages)} cia.gov pages", flush=True)
    # score 0-10: how often the Archive's copy has been opened, on a log scale, plus a little for records that carry a date and a real title
    pops = sorted(d["pop"] for d in docs) or [0]
    def pct(v):
        import bisect
        return bisect.bisect_left(pops, v) / len(pops)
    for d in docs:
        d["score"] = round(max(0, min(10, 2 + 6 * pct(d["pop"]) ** 3 + 0.3 * d["quality"])), 1)
    for p in pages:
        p["score"] = 9.0 if p["types"][0] in ("artifact", "exhibit") else 8.5
    seen, rows = set(), []
    # when there are more records than the page can carry, the subject shelves are kept whole and the cut falls on the
    # office paperwork ("Inside the Agency", "Everything Else") and on bulletins that carry no date, weakest first
    undated = sorted((d for d in docs if d["field"] == "briefs" and not d["date"]), key=lambda d: -d["pop"])
    keep_briefs = {d["id"] for d in undated[:2500]}   # the most-opened undated bulletins stay; thousands more differ only by number
    def rank(d):
        bulk = d["field"] in ("agency", "other") or (d["field"] == "briefs" and not d["date"] and d["id"] not in keep_briefs)
        return (1 if bulk else 0, -d["quality"], -d["score"])
    for r in pages + sorted(docs, key=rank):
        if r["id"] not in seen:
            seen.add(r["id"])
            rows.append(r)
    dropped = max(0, len(rows) - MAX_ROWS)
    rows = rows[:MAX_ROWS]   # keeps the page quick; the records left out are the ones with no date and no readable title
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
    # date is left empty on purpose: Intel has no weekly issues. The real date is in the detail record; the decade is the topic.
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["name"], p["field"], p["types"], p["score"], None, None, "u", 0, p["chunk"],
                                                 1 if p["desc"] else 0, 0, "c", p["decade"]]) for p in rows) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"] + ((" " + p["docno"]) if p["docno"] else ""), p["owner"]]) for p in rows) + "\n]\n")
    decades = sorted({p["decade"] for p in rows if p["decade"]})
    gz("subcats.json", dumps({d: d for d in decades} | {d[:4]: d for d in decades}))
    for c in range(rows[-1]["chunk"] + 1):
        chunk = {}
        for p in rows[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            chunk[p["id"]] = {"title": p["title"], "owner": p["owner"], "abstract": None if p.get("public") else p["desc"],
                              "summary": p["desc"] if p.get("public") else None, "points": [], "inventors": [p["source"]] if p["source"] else [],
                              "cpc": [], "related": rel.get(p["id"], []), "link": p["link"], "pmc": p["more"], "published": p["date"],
                              "evidence": p["evidence"] + ((" · " + p["docno"]) if p["docno"] else ""), "license": None, "img": p["img"]}
        gz(f"detail-{c}.json", dumps(chunk))
    owners = collections.defaultdict(lambda: {"n": 0, "fields": collections.Counter()})
    for p in rows:
        owners[p["owner"]]["n"] += 1
        owners[p["owner"]]["fields"][p["field"]] += 1
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "v": int(time.time()), "lib": "intel",
        "total": len(rows), "with_drawing": 0, "with_summary": sum(1 for p in rows if p["desc"]), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in rows if p["field"] == k)} for k, v in FIELDS.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in rows if k in p["types"])} for k, v in TYPES.items()],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "government": [],
                   "company": [{"name": n, "n": o["n"], "field": o["fields"].most_common(1)[0][0]} for n, o in sorted(owners.items(), key=lambda x: -x[1]["n"])]},
        "owner_counts": {"company": len(owners)},
        "on_this_day": {},
    }
    today = collections.defaultdict(list)
    for p in sorted(rows, key=lambda p: -p["score"]):
        if p["date"] and len(today[p["date"][5:]]) < 12:
            today[p["date"][5:]].append(p["id"])
    meta["on_this_day"] = dict(today)
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{len(rows)} records kept ({dropped} left out), {rows[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB")
    for f in meta["fields"]:
        print(f"  {f['n']:7,}  {f['label']}")


if __name__ == "__main__":
    main()
