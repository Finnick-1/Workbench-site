#!/usr/bin/env python3
"""Short, readable names for CPC subclasses and main groups, from the official CPC title list.
Usage: python3 tools/cpc_titles.py <folder with cpc-section-*.txt>  ->  tools/cpc/titles.json
The title list is published at cooperativepatentclassification.org (CPCTitleList*.zip)."""
import glob, json, re, sys

def clean(t):
    t = re.sub(r"\{|\}", "", t)
    while True:                                   # drop (references ...) including nested ones
        u = re.sub(r"\([^()]*\)", "", t)
        if u == t: break
        t = u
    t = t.split(";")[0]
    t = re.sub(r",?\s*(?:e\.g\.|i\.e\.|\bspecially adapted\b|\bcharacteri[sz]ed by\b|\bnot otherwise provided for\b|\bin general\b|\bnot covered by\b|\bnot provided for\b).*$", "", t, flags=re.I)
    t = re.sub(r"\s*\[[^\]]*\]", "", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.-")
    if t.isupper(): t = t.lower()
    t = t[:1].upper() + t[1:]
    return t[:70].rsplit(" ", 1)[0] + "…" if len(t) > 72 else t

def main():
    out = {}
    for f in sorted(glob.glob(sys.argv[1] + "/cpc-section-*.txt")):
        for line in open(f, encoding="utf-8"):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3: continue
            code, level, title = parts[0], parts[1], parts[2]
            if len(code) == 4 or (code.endswith("/00") and level == "0"):
                out[code.replace("/00", "")] = clean(title)
    json.dump(out, open("tools/cpc/titles.json", "w"), indent=0, ensure_ascii=False)
    print(len(out), "titles")

if __name__ == "__main__":
    main()
