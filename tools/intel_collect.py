#!/usr/bin/env python3
"""List the Internet Archive's public mirror of CIA releases (collection cia-collection): metadata only, no files."""
import json, sys, time, urllib.parse, urllib.request
OUT = sys.argv[1]
Q = 'collection:cia-collection AND mediatype:texts'
FIELDS = "identifier,title,date,year,subject,collection,description,downloads,imagecount,creator,publicdate"
UA = "workbench-library-indexer/1.0 (+https://workbenchideas.com)"
import os
CUR = OUT + ".cursor"
cursor = open(CUR).read().strip() if os.path.exists(CUR) else None
n = sum(1 for _ in open(OUT)) if cursor and os.path.exists(OUT) else 0
with open(OUT, "a" if cursor else "w") as f:
    while True:
        url = "https://archive.org/services/search/v1/scrape?" + urllib.parse.urlencode({"q": Q, "fields": FIELDS, "count": 10000, **({"cursor": cursor} if cursor else {})})
        for attempt in range(12):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as r:
                    d = json.loads(r.read())
                break
            except Exception as e:  # noqa: BLE001
                print("  hiccup", str(e)[:80], flush=True); time.sleep(20 * (attempt + 1))
        else:
            sys.exit("archive.org kept failing")
        for it in d.get("items", []):
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
        n += len(d.get("items", []))
        print(f"  {n:,} of {d.get('total', 0):,}", flush=True)
        f.flush(); cursor = d.get("cursor")
        open(CUR, "w").write(cursor or "")
        if not cursor:
            break
        time.sleep(3)
print("done", n)
