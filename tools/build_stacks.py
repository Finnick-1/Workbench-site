#!/usr/bin/env python3
"""
BUILD THE STACKS LIBRARY (medical papers) in the same shape as the patent data, so the same page shows it.

Reads the public `papers` table (only papers that already have their plain-English page) and writes
OUT/meta.json, patents.json.gz, search.json.gz, subcats.json.gz and detail-<n>.json.gz.
The files are served from Cloudflare R2 (tools/upload_stacks.sh), not from this repo.

Usage: python3 tools/build_stacks.py OUT_DIR [CACHE.json]
"""
import collections
import datetime
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stacks_settings as ss   # noqa: E402

URL = "https://evugdkbncakmgxcssptv.supabase.co/rest/v1/papers"
KEY = "sb_publishable_eXUfR3j5lLrF7aNfXf-3jg_ZjyDL1H3"
COLS = "id,title,abstract,pub_date,journal,authors,doi,pmid,pmcid,license,field,careers_ai,fun_score,plain_title,plain_summary,plain_points,evidence,topics"
PAGE, DETAIL_CHUNK, RELATED = 500, 400, 8
STOP = set("the a an of in on for and or to with by from at as is are was were be been this that these those study studies "
           "analysis effect effects among between using based patients patient clinical review case report trial results "
           "after during associated association risk factors treatment outcomes health care use new via its their".split())


def fetch_all():
    rows, last = [], ""
    while True:
        url = f"{URL}?select={COLS}&plain_points=not.is.null&order=id&limit={PAGE}" + (f"&id=gt.{last}" if last else "")
        for attempt in range(6):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"apikey": KEY, "Prefer": "count=none"}), timeout=180) as r:
                    batch = json.loads(r.read())
                break
            except Exception as e:  # noqa: BLE001
                sys.stderr.write(f"  fetch hiccup ({str(e)[:60]}), retrying\n")
                time.sleep(10 * (attempt + 1))
        else:
            raise SystemExit("the database kept failing; try again later")
        rows += batch
        if len(batch) < PAGE:
            return rows
        last = batch[-1]["id"]
        if len(rows) % 20000 == 0:
            print(f"  fetched {len(rows)}", flush=True)


STUDY = [   # first match wins; read from the explainer's short study-type note, then the title
    ("case", r"case (report|series|study)|single patient"),
    ("review", r"review|meta-analysis|meta analysis|guideline|consensus|overview|textbook|chapter|commentary|perspective|editorial|guide|reference|no (new|original|study) data|educational|essay|viewpoint|opinion|protocol|report, no|framework|discussion"),
    ("trial", r"trial|randomi[sz]ed|placebo|crossover"),
    ("lab", r"mice|mouse|rats?\b|animal|zebrafish|pigs?\b|rabbits?|dogs?\b|monkeys?|primates?|cells?\b|in vitro|lab(oratory)? (study|experiment)|tissue|organoid|bacteria|yeast|worms?|flies|\\blab\\b|in vivo|rodent|genome|sequenc|experiment|plant|chemistry|materials"),
    ("survey", r"survey|interview|qualitative|focus group|questionnaire"),
    ("model", r"model(l?ing)?\b|simulation|machine learning|deep learning|\bai\b|algorithm|computational|database analysis|bioinformatic|theoretical|mathematic|proof|public .*data|genetic analysis"),
    ("people", r"cohort|observational|cross-sectional|case-control|patients?|adults?|children|participants|people|women|men\b|registry|records|retrospective|prospective|population|human"),
]


def study_of(p):
    for text in ((p.get("evidence") or "").lower(), (p.get("title") or "").lower()):
        for key, pat in STUDY:
            if re.search(pat, text):
                return key
    return None


# Subject headings that say who was studied, not what about: never a topic chip.
GENERIC = {
    "humans", "female", "male", "adult", "aged", "middle aged", "young adult", "adolescent", "child", "infant", "animals", "mice", "rats",
    "child, preschool", "aged, 80 and over", "infant, newborn", "retrospective studies", "prospective studies", "cross-sectional studies",
    "cohort studies", "surveys and questionnaires", "risk factors", "treatment outcome", "follow-up studies", "case-control studies",
    "prognosis", "time factors", "incidence", "prevalence", "disease models, animal", "mice, inbred c57bl", "cell line, tumor", "review",
    "meta-analysis", "systematic review", "qualitative research", "randomized controlled trial", "case report", "case reports"}
# places and study methods say where or how, not what the paper is about
GENERIC |= {x.lower() for x in """United States|China|Japan|India|Brazil|Germany|France|Italy|Spain|Canada|Australia|United Kingdom|England
|Europe|Africa|Asia|Korea|Republic of Korea|South Korea|Iran|Turkey|Ethiopia|Nigeria|Saudi Arabia|Taiwan|Netherlands|Sweden|Denmark|Norway
|Finland|Poland|Switzerland|Mexico|Egypt|Pakistan|Bangladesh|Indonesia|Thailand|Vietnam|South Africa|Kenya|Uganda|Ghana|Tanzania|Israel
|Africa South of the Sahara|Developing Countries|Longitudinal Studies|Interviews as Topic|Risk Assessment|Reproducibility of Results
|Pilot Projects|Feasibility Studies|Focus Groups|Double-Blind Method|Single-Blind Method|Sensitivity and Specificity|Predictive Value of Tests
|Research Design|Algorithms|Models, Biological|Models, Theoretical|Computer Simulation|Signal Transduction|Cell Line|Cells, Cultured
|Biomarkers|Mutation|Phenotype|Genotype|Severity of Illness Index|Logistic Models|Proportional Hazards Models|Odds Ratio|ROC Curve
|Registries|Databases, Factual|Electronic Health Records|Surveys|Questionnaires|Mendelian Randomization Analysis|Nutrition Surveys
|Cross-Sectional Study|Cohort Study|Systematic Reviews as Topic|Randomized Controlled Trials as Topic|Clinical Trials as Topic
|Kaplan-Meier Estimate|Multivariate Analysis|Regression Analysis|Case-Control Study|Retrospective Study|Prospective Study|Mice, Knockout
|Rats, Sprague-Dawley|Mice, Inbred BALB C|Disease Progression|Recurrence|Pregnancy|Disease Models|Comorbidity|Risk|Survival Analysis
|Survival Rate|Machine learning|Deep learning|Artificial intelligence|Epidemiology|Mortality|Prediction""".replace("\n", "").split("|")}


def assign_topics(papers):
    """One topic per paper: of its subject headings and keywords, the one most common in the library
    (so chips gather papers), skipping who-was-studied headings. Returns {4-letter key: name}."""
    norm = lambda s: re.sub(r"\s+", " ", s.strip().lower())
    count, shown = collections.Counter(), {}
    for p in papers:
        seen = set()
        for t in p.get("topics") or []:
            k = norm(t)
            if k and k not in GENERIC and k not in seen and 3 <= len(k) <= 48:
                seen.add(k)
                count[k] += 1
                shown.setdefault(k, collections.Counter())[t.strip()] += 1
        p["_t"] = seen
    cap = max(40, len(papers) // 25)                      # a heading on more than 4% of papers is too broad to be a topic
    good = {k for k, n in count.items() if 6 <= n <= cap}
    keys, names = {}, {}
    for p in papers:
        best = max((k for k in p["_t"] if k in good), key=lambda k: (count[k], k), default=None)
        if best and best not in keys:
            keys[best] = "t" + format(len(keys), "03x")
            name = shown[best].most_common(1)[0][0]
            names[keys[best]] = name if any(c.isupper() for c in name[1:]) else name[:1].upper() + name[1:]
        p["topic"] = keys.get(best)
    return names


def week_of(date):
    """Papers come out every day; the weekly magazine needs one date per week: that week's Monday."""
    d = datetime.date.fromisoformat(date)
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def related(papers):
    """Papers that share rare title words, the same journal, field and readers."""
    toks = {}
    for p in papers:
        t = {"w:" + w for w in set(re.findall(r"[a-z][a-z0-9-]{3,}", p["title"].lower())) - STOP}
        t |= {"k:" + c for c in p["careers"]}
        t.add("f:" + (p.get("field") or "other"))
        toks[p["id"]] = t
    index = collections.defaultdict(list)
    for pid, ts in toks.items():
        for t in ts:
            index[t].append(pid)
    n = len(papers)
    weight = {t: math.log(n / len(ids)) * (2.0 if t[0] == "w" else 0.3) for t, ids in index.items() if 1 < len(ids) <= 400}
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
    out = sys.argv[1]
    cache = sys.argv[2] if len(sys.argv) > 2 else None
    os.makedirs(out, exist_ok=True)
    if cache and os.path.exists(cache):
        papers = json.load(open(cache))
    else:
        papers = fetch_all()
        if cache:
            json.dump(papers, open(cache, "w"))
    papers = [p for p in papers if p.get("pub_date") and p.get("plain_title")]
    for p in papers:
        p["careers"] = [c for c in (p.get("careers_ai") or []) if c in ss.CAREERS]
        p["week"] = week_of(p["pub_date"])
        p["field"] = p.get("field") if p.get("field") in ss.FIELDS else "other"
    papers.sort(key=lambda p: (p["field"], -(p.get("fun_score") or 0), p["id"]))
    figs_path = os.path.join(HERE, "stacks_figs.json")                    # first figures, packed by tools/paper_figs.py
    figs = json.load(open(figs_path)) if os.path.exists(figs_path) else {}
    topic_names = assign_topics(papers)
    rel = related(papers)
    for i, p in enumerate(papers):
        p["chunk"] = i // DETAIL_CHUNK

    # Same row as patents.json, plus [14] the kind of study: [id, name, field, careers, score, sprite, date, kind, famous, chunk, hasSummary, hasStory, ownerType, topic]
    compact = [[p["id"], p["plain_title"], p["field"], p["careers"], p.get("fun_score") or 0, figs.get(p["id"]), p["week"], "u", 0, p["chunk"],
                1, 0, "c" if p.get("journal") else None, p.get("topic"), study_of(p)] for p in papers]
    def gz(name, text):
        with gzip.open(f"{out}/{name}.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            f.write(text)
    dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    gz("patents.json", "[\n" + ",\n".join(dumps(r) for r in compact) + "\n]\n")
    gz("search.json", "[\n" + ",\n".join(dumps([p["id"], p["title"], p.get("journal")]) for p in papers) + "\n]\n")
    gz("subcats.json", dumps(topic_names))
    for c in range(papers[-1]["chunk"] + 1):
        chunk = {}
        for p in papers[c * DETAIL_CHUNK:(c + 1) * DETAIL_CHUNK]:
            link = (f"https://doi.org/{p['doi']}" if p.get("doi") else
                    f"https://pmc.ncbi.nlm.nih.gov/articles/{p['pmcid']}/" if p.get("pmcid") else
                    f"https://pubmed.ncbi.nlm.nih.gov/{p['pmid']}/" if p.get("pmid") else None)
            authors = [a.strip() for a in (p.get("authors") or "").rstrip(".").split(",") if a.strip()]
            chunk[p["id"]] = {"title": p["title"], "owner": p.get("journal"), "abstract": p.get("abstract"),
                              "summary": p.get("plain_summary"), "points": p.get("plain_points") or [],
                              "inventors": authors[:12] + ([f"and {len(authors) - 12} more"] if len(authors) > 12 else []),
                              "cpc": [], "related": rel.get(p["id"], []), "link": link, "published": p["pub_date"],
                              "evidence": p.get("evidence"), "license": p.get("license"),
                              "pmc": f"https://pmc.ncbi.nlm.nih.gov/articles/{p['pmcid']}/" if p.get("pmcid") else None}
        gz(f"detail-{c}.json", dumps(chunk))

    journals = collections.defaultdict(lambda: {"n": 0, "fields": collections.Counter()})
    for p in papers:
        if p.get("journal"):
            journals[p["journal"]]["n"] += 1
            journals[p["journal"]]["fields"][p["field"]] += 1
    top = sorted(journals.items(), key=lambda x: -x[1]["n"])[:40]
    today = collections.defaultdict(list)
    for p in papers:
        today[p["pub_date"][5:]].append(p["id"])
    meta = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "v": int(time.time()), "lib": "stacks",
        "total": len(papers), "with_drawing": sum(1 for p in papers if p["id"] in figs), "with_summary": len(papers), "sheets": 0, "per_row": 10,
        "fields": [{"key": k, "label": v, "n": sum(1 for p in papers if p["field"] == k)} for k, v in ss.FIELDS.items()],
        "careers": [{"key": k, "label": v[0], "group": v[1], "n": sum(1 for p in papers if k in p["careers"])} for k, v in ss.CAREERS.items()],
        "famous": [], "stories": [],
        "owners": {"university": [], "institute": [], "government": [],
                   "company": [{"name": n, "n": o["n"], "field": o["fields"].most_common(1)[0][0]} for n, o in top]},
        "owner_counts": {"company": len(journals)},
        "on_this_day": {k: v[:12] for k, v in today.items()},
    }
    json.dump(meta, open(f"{out}/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(f"{out}/{f}") for f in os.listdir(out))
    print(f"{len(papers)} papers, {papers[-1]['chunk'] + 1} detail chunks, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
