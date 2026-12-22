#!/usr/bin/env python3
"""
BUILD A SUBJECT JOURNAL LIBRARY (Space & Physics, AI & Computing, Engineering & Materials, Nature & Environment)
in the same shape as the patent data, so the same page shows it. Free and with no AI: the newest open-access
journal articles in a subject, from the OpenAlex index, shown with their original titles and abstracts.

  collect:  python3 tools/build_journals.py collect KEY WORKS.jsonl [DAYS] [MAX up to 10000]
  build:    python3 -I tools/build_journals.py build KEY WORKS.jsonl OUT_DIR
  upload:   bash tools/upload_lib.sh OUT_DIR KEY

KEY is one of LIBS below. The page's entry for each library is in tools/index.src.html (const LIBS).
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

# key -> (id prefix, OpenAlex field ids). Fields: 31 Physics and Astronomy, 17 Computer Science, 22 Engineering,
# 25 Materials Science, 23 Environmental Science, 11 Agricultural and Biological Sciences, 19 Earth and Planetary Sciences.
LIBS = {
    "space": ("WS", "31"),
    "computing": ("WC", "17"),
    "engineering": ("WE", "22|25"),
    "nature": ("WN", "23|11|19"),
}
API = "https://api.openalex.org/works"
SELECT = "id,title,publication_date,doi,cited_by_count,primary_location,authorships,topics,abstract_inverted_index"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
DETAIL_CHUNK, RELATED = 400, 8
STOP = set("the a an of in on for and or to with by from at as is are was were be been this that these those study studies analysis "
           "effect effects using based results new via its their method methods approach model models paper research toward towards".split())


def collect(key, path, days=60, cap=12000):
    fields = LIBS[key][1]
    today = datetime.date.today()
    flt = (f"primary_topic.field.id:{fields},from_publication_date:{today - datetime.timedelta(days=days)},to_publication_date:{today},"
           "open_access.is_oa:true,has_abstract:true,language:en,type:article,primary_location.source.type:journal")
    page, n, cap = 1, 0, min(cap, 10000)   # without an API key OpenAlex serves the first 10,000 results of a search, by page number
    with open(path, "w", encoding="utf-8") as f:
        while page and n < cap:
            url = API + "?" + urllib.parse.urlencode({"filter": flt, "per-page": 200, "sort": "publication_date:desc", "select": SELECT, "page": page})
            for attempt in range(6):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
                        d = json.loads(r.read())
                    break
                except Exception as e:  # noqa: BLE001
                    print("  hiccup", str(e)[:80], flush=True)
                    time.sleep(15 * (attempt + 1))
            else:
                sys.exit("OpenAlex kept failing; try again later")
            for w in d.get("results", []):
                f.write(json.dumps(w, ensure_ascii=False) + "\n")
            n += len(d.get("results", []))
            page = page + 1 if len(d.get("results", [])) == 200 else None
            print(f"  {n:,} of {d.get('meta', {}).get('count', 0):,}", flush=True)
            time.sleep(0.3)
    print("collected", n)


def abstract(inv):
    if not inv:
        return ""
    words = sorted((pos, w) for w, ps in inv.items() for pos in ps)
    return re.sub(r"^(Abstract|ABSTRACT)[:.\s]+", "", " ".join(w for _, w in words))[:6000]


def clean(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t or "")).strip()


def week_of(date):
    d = datetime.date.fromisoformat(date)
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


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


def build(key, path, out):
    prefix = LIBS[key][0]
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.gz")):
        os.remove(old)
    papers, seen, names = [], set(), {}
    for line in open(path, encoding="utf-8"):
        w = json.loads(line)
        title, ab = clean(w.get("title")), clean(abstract(w.get("abstract_inverted_index")))
        wid = (w.get("id") or "").rsplit("/", 1)[-1]
        if not re.match(r"^W\d+$", wid) or wid in seen or len(title) < 12 or len(ab) < 200 or not w.get("publication_date"):
            continue
        seen.add(wid)
        subs = []
        for t in w.get("topics") or []:
            s = t.get("subfield") or {}
            k = "s" + (s.get("id") or "").rsplit("/", 1)[-1]
            if len(k) > 1 and k not in subs:
                subs.append(k)
                names[k] = s.get("display_name")
        if not subs:
            continue
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        authors = [a["author"]["display_name"] for a in (w.get("authorships") or []) if (a.get("author") or {}).get("display_name")]
        topic = ((w.get("topics") or [{}])[0].get("display_name") or "")[:60] or None
        papers.append({"id": prefix + wid[1:], "title": title[:400], "abstract": ab, "date": w["publication_date"], "field": subs[0], "careers": subs[:3],
                       "journal": src.get("display_name"), "authors": authors, "link": w.get("doi") or loc.get("landing_page_url"),
                       "license": loc.get("license"), "cites": w.get("cited_by_count") or 0, "topic": topic})
    if not papers:
        sys.exit("no papers to build from")
    # No AI grade here. The score only spreads papers out: longer, fuller records and any early citations rank a little higher.
    for p in papers:
        h = int(p["id"][2:]) % 1000 / 1000
        p["score"] = round(min(10, 5 + 2.5 * h + min(1.5, 0.5 * p["cites"]) + (0.5 if p["license"] else 0) + (0.5 if len(p["abstract"]) > 900 else 0)), 1)
        p["week"] = week_of(p["date"])
    count = collections.Counter(p["field"] for p in papers)
    small = {k for k, n in count.items() if n < max(25, len(papers) // 250)}
    for p in papers:
        if p["field"] in small:
            p["field"] = "other"
    fields = {k: names[k] for k, _ in count.most_common() if k not in small}
    if small:
        fields["other"] = "Other subjects"
    careers = collections.Counter(c for p in papers for c in p["careers"])
    keep = {k for k, n in careers.items() if n >= 20}
    for p in papers:
        p["careers"] = [c for c in p["careers"] if c in keep]
    topic_key = {}
    for p in papers:
        if p["topic"]:
            p["topic_k"] = topic_key.setdefault(p["topic"], f"t{len(topic_key):04d}")
    papers.sort(key=lambda p: (list(fields).index(p["field"]), -p["score"], p["id"]))
    rel = related(papers)
    for i, p in enumerate(papers):
        p["chunk"] = i // DETAIL_CHUNK

    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    # Same row as patents.json: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    gz("patents.json", "[\n" + ",\n".join(dumps([p["id"], p["title"][:180], p["field"], p["careers"], p["score"], None, p["week"], "u", 0, p["chunk"],
                                                 0, 0, "c" if p["journal"] else None, p.get("topic_k")]) for p in papers) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"], p["journal"]]) for p in papers) + "\n]\n")
    gz("subcats.json", dumps({k: t for t, k in topic_key.items()}))
    for c in range(papers[-1]["chunk"] + 1):
        chunk = {}
        for p in papers[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            a = p["authors"]
            chunk[p["id"]] = {"title": p["title"], "owner": p["journal"], "abstract": p["abstract"], "summary": None, "points": [],
                              "inventors": a[:12] + ([f"and {len(a) - 12} more"] if len(a) > 12 else []), "cpc": [], "related": rel.get(p["id"], []),
                              "link": p["link"], "pmc": None, "published": p["date"], "evidence": None, "license": p["license"]}
        gz(f"detail-{c}.json", dumps(chunk))
    journals = collections.defaultdict(lambda: {"n": 0, "fields": collections.Counter()})
    today = collections.defaultdict(list)
    for p in papers:
        if p["journal"]:
            journals[p["journal"]]["n"] += 1
            journals[p["journal"]]["fields"][p["field"]] += 1
        today[p["date"][5:]].append(p["id"])
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "v": int(time.time()), "lib": key,
        "total": len(papers), "with_drawing": 0, "with_summary": 0, "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in papers if p["field"] == k)} for k, v in fields.items()],
        "careers": [{"key": k, "label": names[k], "group": "Topics", "n": careers[k]} for k in sorted(keep, key=lambda k: -careers[k])],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "government": [],
                   "company": [{"name": n, "n": o["n"], "field": o["fields"].most_common(1)[0][0]} for n, o in sorted(journals.items(), key=lambda x: -x[1]["n"])[:40]]},
        "owner_counts": {"company": len(journals)},
        "on_this_day": {k: v[:12] for k, v in today.items()},
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{key}: {len(papers)} papers, {len(fields)} shelves, {papers[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB, {min(p['date'] for p in papers)} to {max(p['date'] for p in papers)}")


if __name__ == "__main__":
    cmd, key = sys.argv[1], sys.argv[2]
    if key not in LIBS:
        sys.exit("unknown library: " + key)
    if cmd == "collect":
        collect(key, sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 60, int(sys.argv[5]) if len(sys.argv) > 5 else 10000)
    else:
        build(key, sys.argv[3], sys.argv[4])
