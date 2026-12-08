"""Patents the USPTO withdrew after granting them have no official document (the PDF link is a 404).
Downloads the USPTO's withdrawn-numbers list, keeps the ones in our catalog (plus withdrawn_extra.json,
ids found dead by a link check before they reached the list) and writes withdrawn.json, which
make_page.py builds into the page. Run before make_page.py after each new week of data."""
import gzip, io, json, os, re, sys, urllib.request, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://www.uspto.gov/sites/default/files/documents/withdrawn.zip?download"
norm = lambda i: i.lstrip("0") if i[:1].isdigit() else i
rows = json.loads(gzip.open(os.path.join(HERE, "..", "data", "patents.json.gz")).read())
ours = {norm(r[0]): r[0] for r in rows}
req = urllib.request.Request(URL, headers={"User-Agent": "workbench-site-build"})
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req, timeout=120).read()))
listed = set()
for name in z.namelist():
    for tok in re.findall(r"[A-Z]*\d+", z.read(name).decode("latin-1")):
        listed.add(norm(tok))
extra_path = os.path.join(HERE, "withdrawn_extra.json")
extra = set(json.load(open(extra_path))) if os.path.exists(extra_path) else set()
out = sorted({ours[n] for n in listed if n in ours} | {i for i in extra if norm(i) in ours})
json.dump(out, open(os.path.join(HERE, "withdrawn.json"), "w"))
print(f"withdrawn.json: {len(out)} of {len(ours):,} catalog patents are withdrawn ({', '.join(z.namelist())})")
