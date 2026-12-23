#!/usr/bin/env python3
"""
List NASA's public technical reports (NASA Technical Reports Server, ntrs.nasa.gov) that have a document to read.
Metadata only, no files. Free, no key. The server serves at most 10,000 results per search, so each year is
fetched on its own and split into shorter date ranges when it holds more than that.

Usage: python3 tools/nasa_collect.py OUT_DIR FIRST_YEAR LAST_YEAR
Writes OUT_DIR/y<year>.jsonl (one slim record per line). A finished year is skipped on a re-run.
"""
import datetime
import json
import os
import sys
import time
import urllib.request

API = "https://ntrs.nasa.gov/api/citations/search"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
SIZE, LIMIT = 100, 10000


def search(body):
    data = json.dumps(body).encode()
    for attempt in range(8):
        try:
            req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  hiccup", str(e)[:80], flush=True)
            time.sleep(15 * (attempt + 1))
    sys.exit("NASA's server kept failing; run again later (finished years are kept)")


def slim(r):
    pubs = r.get("publications") or [{}]
    date = (pubs[0].get("publicationDate") or r.get("distributionDate") or r.get("created") or "")[:10]
    aff = sorted(r.get("authorAffiliations") or [], key=lambda a: a.get("sequence") or 0)
    authors = [((a.get("meta") or {}).get("author") or {}).get("name") for a in aff]
    orgs = [((a.get("meta") or {}).get("organization") or {}).get("name") for a in aff]
    pdf = next((d.get("links", {}).get("pdf") or d.get("links", {}).get("original") for d in (r.get("downloads") or []) if d.get("links")), None)
    return {"id": r.get("id"), "title": r.get("title"), "abstract": (r.get("abstract") or "")[:2500], "type": r.get("stiType"),
            "typeName": r.get("stiTypeDetails"), "cats": r.get("subjectCategories") or [], "keys": (r.get("keywords") or [])[:8],
            "center": (r.get("center") or {}).get("name"), "authors": [a for a in authors if a][:14], "org": next((o for o in orgs if o), None),
            "date": date, "pdf": pdf, "journal": pubs[0].get("publicationName"), "nums": [n for n in (r.get("otherReportNumbers") or []) if isinstance(n, str)][:3]}


def fetch(f, start, end):
    """All records published from start to end (dates, inclusive); splits the range when it is too big for one search."""
    base = {"disseminated": "DOCUMENT_AND_METADATA", "distribution": "PUBLIC", "published": {"gte": start.isoformat(), "lte": end.isoformat()},
            "sort": {"field": "published", "order": "asc"}}
    total = search({**base, "page": {"size": 1, "from": 0}})["stats"]["total"]
    if total > LIMIT and start < end:
        mid = start + (end - start) // 2
        return fetch(f, start, mid) + fetch(f, mid + datetime.timedelta(days=1), end)
    n = 0
    for frm in range(0, min(total, LIMIT), SIZE):
        res = search({**base, "page": {"size": SIZE, "from": frm}}).get("results") or []
        for r in res:
            f.write(json.dumps(slim(r), ensure_ascii=False) + "\n")
        n += len(res)
        time.sleep(0.4)
    return n


def main():
    out, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    for year in range(first, last + 1):
        path = os.path.join(out, f"y{year}.jsonl")
        if os.path.exists(path):
            continue
        with open(path + ".part", "w", encoding="utf-8") as f:
            n = fetch(f, datetime.date(year, 1, 1), datetime.date(year, 12, 31))
        os.replace(path + ".part", path)
        print(f"{year}: {n:,}", flush=True)
    print("done")


if __name__ == "__main__":
    main()
