#!/usr/bin/env python3
"""Fetch public cia.gov pages (museum artifacts, exhibits, stories, publications, headquarters) listed in its sitemap.
Honors robots.txt: only HTML pages (no .json), 10 seconds between requests. Safe to re-run: saved pages are skipped."""
import hashlib, os, re, sys, time, urllib.request
OUT, DELAY = sys.argv[1], 10
UA = "Mozilla/5.0 (compatible; workbench-library-indexer/1.0; +https://workbenchideas.com)"
KEEP = ("/legacy/museum/artifact/", "/legacy/museum/exhibit/", "/legacy/museum/the-debrief/", "/stories/story/",
        "/resources/publications/", "/legacy/headquarters/")
def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()
sm = get("https://www.cia.gov/sitemap/sitemap-0.xml").decode("utf-8", "replace")
urls = [u for u in re.findall(r"<loc>(.*?)</loc>", sm) if any(k in u for k in KEEP) and not u.rstrip("/").endswith(("publications", "publications-list", "headquarters"))]
print(len(urls), "pages wanted", flush=True)
open(os.path.join(OUT, "_urls.txt"), "w").write("\n".join(urls))
done = fail = 0
for i, u in enumerate(urls):
    path = os.path.join(OUT, hashlib.md5(u.encode()).hexdigest() + ".html")
    if os.path.exists(path) and os.path.getsize(path) > 20000:
        continue
    time.sleep(DELAY)
    try:
        body = get(u)
        open(path, "wb").write(b"<!-- " + u.encode() + b" -->\n" + body)
        done += 1
    except Exception as e:  # noqa: BLE001
        fail += 1
        print("  failed", u, str(e)[:80], flush=True)
        time.sleep(30)
    if (done + fail) % 25 == 0:
        print(f"  {i + 1}/{len(urls)} fetched {done} failed {fail}", flush=True)
print(f"done: fetched {done}, failed {fail}")
