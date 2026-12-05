#!/usr/bin/env python3
"""
List patent ids that still need a drawing: everything in the catalog that is
not yet in img/sprites.json and not in the known no-drawing list. Split into
N shards; print shard K (0-based) to stdout, one id per line.

Usage: python3 todo_ids.py N K [IMG_DIR]
"""
import json
import os
import sys
import urllib.request

URL = "https://evugdkbncakmgxcssptv.supabase.co/rest/v1/patents?select=id&order=id"
KEY = "sb_publishable_eXUfR3j5lLrF7aNfXf-3jg_ZjyDL1H3"


def main():
    n, k = int(sys.argv[1]), int(sys.argv[2])
    img = sys.argv[3] if len(sys.argv) > 3 else "img"
    done = set(json.load(open(f"{img}/sprites.json"))) if os.path.exists(f"{img}/sprites.json") else set()
    skip = set(json.load(open(f"{img}/no-drawing.json"))) if os.path.exists(f"{img}/no-drawing.json") else set()
    ids, start = [], 0
    try:
        while True:
            req = urllib.request.Request(URL, headers={"apikey": KEY, "Range": f"{start}-{start + 999}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                batch = [row["id"] for row in json.loads(r.read())]
            ids += batch
            if len(batch) < 1000:
                break
            start += 1000
    except Exception as e:  # noqa: BLE001  (the database answers 500 while the agents are busy)
        local = os.path.join(os.path.dirname(img), "data", "patents.json")
        sys.stderr.write(f"database unavailable ({str(e)[:40]}); using the last built catalog {local}\n")
        import gzip
        opener = gzip.open(local + ".gz", "rt") if os.path.exists(local + ".gz") else open(local)
        ids = [row[0] for row in json.load(opener)]
    todo = [i for i in ids if i not in done and i not in skip]
    mine = todo[k::n]
    sys.stderr.write(f"{len(ids)} in catalog, {len(todo)} need drawings, shard {k}/{n} takes {len(mine)}\n")
    print("\n".join(mine))


if __name__ == "__main__":
    main()
