"""
THE WORKBENCH: YOUR SETTINGS
Everything that decides what counts as "good" lives in this one file.
Edit it on GitHub (pencil icon) and the next run uses the new settings.
"""

# ---------------------------------------------------------------------------
# 1. FIELDS: how patents are sorted, by classification (CPC) code.
#    Each patent goes to the field whose code prefix best matches its main
#    code (the longest matching prefix wins). Set "on" to False to skip a field.
#    Format: key: {"on": True/False, "label": name shown to readers, "codes": [...]}
# ---------------------------------------------------------------------------
def _f(label, *codes, on=True):
    return {"on": on, "label": label, "codes": list(codes)}

FIELDS = {
    "dental":        _f("Dental", "A61C"),
    "devices":       _f("Medical devices", "A61B", "A61F", "A61M", "A61N", "A61G", "A61H", "A61J", "A61L"),
    "drugs":         _f("Drugs & biotech", "A61K", "A61P", "C07", "C12"),
    "personal-care": _f("Personal care", "A61Q", "A45", "A46"),
    "plants":        _f("Plants & breeding", "A01H"),
    "farming-food":  _f("Farming & food", "A01", "A21", "A22", "A23", "A24"),
    "home":          _f("Home & furniture", "A47"),
    "apparel":       _f("Clothing & footwear", "A41", "A42", "A43", "A44"),
    "sports":        _f("Sports & games", "A63"),
    "safety":        _f("Safety & firefighting", "A62"),
    "robotics":      _f("Robotics", "B25J"),
    "tools":         _f("Tools & manufacturing", "B21", "B22", "B23", "B24", "B25", "B26", "B27", "B28", "B29", "B30", "B33"),
    "materials":     _f("Chemistry & materials", "B01", "B05", "B32", "B82", "C01", "C02", "C03", "C04", "C08", "C09", "C10", "C11", "C21", "C22", "C23", "C25", "C30"),
    "packaging":     _f("Printing & packaging", "B41", "B42", "B43", "B44", "B65", "B66", "B67"),
    "aerospace":     _f("Aerospace", "B64"),
    "vehicles":      _f("Vehicles & transport", "B60", "B61", "B62", "B63"),
    "textiles":      _f("Textiles & paper", "D"),
    "construction":  _f("Construction & mining", "E"),
    "engines":       _f("Engines & machinery", "F01", "F02", "F03", "F04", "F15", "F16", "F17"),
    "heating":       _f("Heating, lighting & cooling", "F21", "F22", "F23", "F24", "F25", "F26", "F27", "F28"),
    "weapons":       _f("Weapons & explosives", "F41", "F42", "C06"),
    "ai":            _f("AI & machine learning", "G06N"),
    "computing":     _f("Computing & software", "G06", "G11", "G16"),
    "measurement":   _f("Measurement & optics", "G01", "G02", "G03", "G04"),
    "control":       _f("Control, signals & displays", "G05", "G07", "G08", "G09", "G10"),
    "nuclear":       _f("Nuclear", "G21"),
    "energy":        _f("Energy & batteries", "H01M", "H02", "Y02E"),
    "chips":         _f("Semiconductors & electronics", "H01", "H03", "H05", "H10"),
    "telecom":       _f("Telecommunications", "H04"),
    "other":         _f("Other", "A", "B", "C", "F", "G", "H", "Y"),
}

# The writer takes at most this many stories from one field per run,
# so one busy field cannot crowd out the rest.
MAX_STORIES_PER_FIELD = 3

# ---------------------------------------------------------------------------
# 2. RULE FILTERS: free scoring before any AI sees the patent.
#    Each patent starts at 0 points.
# ---------------------------------------------------------------------------

# Organizations whose patents get a boost (matched anywhere in the name,
# not case-sensitive). Add universities, startups and companies you follow.
WATCHLIST = {
    "university": 3,
    "college": 3,
    "institute of technology": 3,
    "mayo": 3,
    "align technology": 2,
    "dentsply": 2,
    "3m": 1,
    "colgate": 1,
    "procter": 1,
    "ivoclar": 2,
    "straumann": 2,
}

# Very frequent filers: most of their patents are routine, so a small penalty.
HIGH_VOLUME_PENALTY = {
    "samsung": -1,
    "international business machines": -1,
    "qualcomm": -1,
    "lg electronics": -1,
}

# Titles that are only these generic words get a penalty.
VAGUE_TITLE_WORDS = {"system", "systems", "method", "methods", "apparatus", "device",
                     "devices", "and", "for", "of", "the", "a", "an", "same", "using",
                     "thereof", "operating", "process", "processes"}
VAGUE_TITLE_PENALTY = -3

# Abstracts shorter than this (in words) are dropped: too little to explain.
MIN_ABSTRACT_WORDS = 25

# ---------------------------------------------------------------------------
# 3. HOW MANY GO THROUGH EACH STAGE (these limits also cap your API bill)
# ---------------------------------------------------------------------------
MAX_TRIAGE = 20000      # most patents scored per run. Set high: score everything.
TRIAGE_WORKERS = 8      # how many patents the scorer reads at the same time
TRIAGE_MINUTES = 75     # the scorer stops after this long; the rest wait for the next run
MIN_TRIAGE_SCORE = 6    # a "strong" AI score (1-10): these always get a write-up
WEEKLY_FLOOR_SCORE = 4  # if too few are strong, fill up to MAX_WRITE with the best down to this score
MAX_WRITE = 20          # most full stories written per week. Raise for more stories.

MAX_FACT_CHECKS = 150   # most stories fact-checked per run
DRAWING_MINUTES = 40     # the drawing fetcher stops after this long

# ---------------------------------------------------------------------------
# 3b. SPENDING LIMITS (US dollars per run). Each agent stops when it reaches
#     its limit and picks up where it left off on the next run.
# ---------------------------------------------------------------------------
TRIAGE_BUDGET_USD = 10.00   # scoring and career sorting
WRITER_BUDGET_USD = 3.00    # writing stories
CHECK_BUDGET_USD = 2.00     # fact-checking stories
REVISE_BUDGET_USD = 2.00    # correcting stories the fact-checker flagged
MAX_REVISIONS = 2           # times a flagged story is corrected before it is left for you

# Prices in dollars per million tokens (input, output). Update these if
# Anthropic changes its prices: platform.claude.com/docs/en/about-claude/pricing
PRICES_PER_MILLION = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}

# ---------------------------------------------------------------------------
# 4. AI MODELS
# ---------------------------------------------------------------------------
TRIAGE_MODEL = "claude-haiku-5-5"    # fast and cheap: scores title + abstract
WRITER_MODEL = "claude-sonnet-5-5"   # better writer: only sees the finalists
CHECK_MODEL = "claude-sonnet-5-5"    # fact-checker: compares each story with its patent

# ---------------------------------------------------------------------------
# 5. THE RUBRIC: what "good" means. Edit freely. This is your editorial voice.
# ---------------------------------------------------------------------------
RUBRIC = """Score this patent 1-10 for an invention magazine read by engineers,
clinicians and curious builders.

High scores need most of these:
- A tangible thing or clear method that can be explained in one sentence
- Solves a problem a reader would recognize
- Surprising, or a genuinely new approach, not a tweak to an existing product
- Could plausibly reach real use within 10 years

Low scores:
- Software plumbing, minor packaging, label or user-interface changes
- Vague claims where it is unclear what was actually invented
- A small variation on a well-known product

Be strict. Most patents should score 3 to 5. Reserve 8 and above for ones
you would genuinely tell a friend about."""

# ---------------------------------------------------------------------------
# 6. HOW FAR BACK EACH RUN LOOKS (days). Overlap is harmless.
# ---------------------------------------------------------------------------
LOOKBACK_DAYS = 9    # covers the most recent Tuesday release, even on a Friday run
