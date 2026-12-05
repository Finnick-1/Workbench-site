#!/usr/bin/env python3
"""
Dump the public patent catalog from Supabase to one JSON file for build_site.py.
Uses the project's public (publishable) key: the catalog is readable by anyone.

Usage: python3 fetch_db.py OUT.json
"""
import json
import sys
import time
import urllib.request

URL = "https://evugdkbncakmgxcssptv.supabase.co/rest/v1/patents"
KEY = "sb_publishable_eXUfR3j5lLrF7aNfXf-3jg_ZjyDL1H3"
COLS = ("id,title,abstract,grant_date,assignee,assignee_type,inventors,cpc_codes,field,"
        "triage_score,fun_score,careers_cpc,careers_ai,plain_title,headline,plain_summary,plain_points,kind,famous,deep")


PAGE = 500


def fetch(url, rng=None):
    """GET with retries: the database can answer 500/503 while the agents are busy."""
    headers = {"apikey": KEY, "Prefer": "count=none"}
    if rng:
        headers["Range"] = rng
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=180) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"  fetch hiccup ({str(e)[:60]}), retrying\n")
            time.sleep(15 * (attempt + 1))
    raise SystemExit("the database kept failing; try again later")


def main():
    rows, last = [], ""
    while True:                                   # keyset paging: fast at any table size
        batch = fetch(f"{URL}?select={COLS}&order=id&limit={PAGE}" + (f"&id=gt.{last}" if last else ""))
        rows += batch
        if len(batch) < PAGE:
            break
        last = batch[-1]["id"]
    # Magazine stories the public may read (published, or fact-checked drafts in the prototype).
    stories = fetch(f"{URL.replace('/patents', '/stories')}?select=patent_id,field,headline,summary,"
                    "why_it_matters,key_points,score,status,check_status,check_notes,created_at&order=score.desc")
    json.dump({"patents": rows, "stories": stories}, open(sys.argv[1], "w"))
    print(f"{len(rows)} patents, {sum(1 for r in rows if r.get('plain_summary'))} with plain summaries, {len(stories)} stories")


if __name__ == "__main__":
    main()
