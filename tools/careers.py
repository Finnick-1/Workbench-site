"""
THE CAREER MAP
Which careers each kind of invention matters to. Edit freely: add a career,
rename one, or change its codes. One patent can belong to several careers.

Each career: key: (label, group, [CPC code prefixes])
The codes give every patent a free first guess. When the scoring agent reads a
patent, it picks the careers itself from this list, which replaces the guess.
"""

CAREERS = {
    # Healthcare
    "dentist":            ("Dentist & dental hygienist", "Healthcare", ["A61C", "A61K6", "A46B"]),
    "physician":          ("Physician & surgeon", "Healthcare", ["A61B", "A61F", "A61M", "A61N"]),
    "nurse":              ("Nurse", "Healthcare", ["A61G", "A61M", "A61J", "A61F13"]),
    "pharmacist":         ("Pharmacist & drug researcher", "Healthcare", ["A61K", "A61P", "C07"]),
    "physical-therapist": ("Physical therapist", "Healthcare", ["A61H", "A63B21", "A63B23", "A61F5"]),
    "optometrist":        ("Optometrist & eye doctor", "Healthcare", ["A61B3", "G02C", "A61F9"]),
    "veterinarian":       ("Veterinarian", "Healthcare", ["A61D", "A01K"]),
    "lab-scientist":      ("Lab scientist & biologist", "Healthcare", ["C12", "G01N", "B01L"]),
    "biomedical-engineer": ("Biomedical engineer", "Healthcare", ["A61B5", "A61F2", "A61L", "A61N", "G16H"]),
    # Skilled trades
    "electrician":        ("Electrician", "Skilled trades", ["H01R", "H02G", "H01H", "H02B"]),
    "plumber":            ("Plumber & pipefitter", "Skilled trades", ["F16L", "E03", "F24D", "F16K"]),
    "hvac":               ("HVAC technician", "Skilled trades", ["F24", "F25", "F28"]),
    "carpenter":          ("Carpenter & woodworker", "Skilled trades", ["B27", "E04F", "B25B", "B25H"]),
    "machinist":          ("Welder & machinist", "Skilled trades", ["B23", "B21", "B24"]),
    "mechanic":           ("Auto mechanic", "Skilled trades", ["B60", "F02", "F16D", "F16H"]),
    "builder":            ("Construction worker & builder", "Skilled trades", ["E04", "E02", "E01", "E21", "B66"]),
    # Food and land
    "chef":               ("Chef & food service", "Food & land", ["A47J", "A23", "A21", "F24C"]),
    "farmer":             ("Farmer & grower", "Food & land", ["A01"]),
    # Engineering and technology
    "software-engineer":  ("Software engineer", "Engineering & tech", ["G06F", "G06Q", "H04L"]),
    "ai-engineer":        ("AI & data scientist", "Engineering & tech", ["G06N", "G06V", "G06T", "G10L"]),
    "electrical-engineer": ("Electrical & chip engineer", "Engineering & tech", ["H01L", "H10", "H03", "H05", "H02"]),
    "telecom-engineer":   ("Network & telecom engineer", "Engineering & tech", ["H04"]),
    "mechanical-engineer": ("Mechanical engineer", "Engineering & tech", ["F16", "F01", "F04", "F15", "B25J"]),
    "robotics-engineer":  ("Robotics engineer", "Engineering & tech", ["B25J", "G05B", "G05D"]),
    "chemical-engineer":  ("Chemist & chemical engineer", "Engineering & tech", ["B01", "C01", "C07", "C08", "C10"]),
    "materials-scientist": ("Materials scientist", "Engineering & tech", ["C22", "C04", "C03", "C09", "B82", "B32"]),
    "civil-engineer":     ("Civil engineer & architect", "Engineering & tech", ["E01", "E02", "E04", "E06"]),
    "aerospace-engineer": ("Aerospace engineer & pilot", "Engineering & tech", ["B64", "F02K", "G08G5"]),
    "automotive-engineer": ("Automotive engineer", "Engineering & tech", ["B60", "B62"]),
    "energy-engineer":    ("Energy & battery engineer", "Engineering & tech", ["H01M", "H02J", "H02S", "F03", "Y02E", "G21"]),
    # Public safety
    "firefighter":        ("Firefighter & safety officer", "Public safety", ["A62"]),
    "defense":            ("Police & military", "Public safety", ["F41", "F42"]),
    # Creative, sport and service
    "teacher":            ("Teacher & trainer", "Creative & service", ["G09B"]),
    "athlete":            ("Athlete & coach", "Creative & service", ["A63B", "A63C"]),
    "game-designer":      ("Game designer", "Creative & service", ["A63F"]),
    "musician":           ("Musician & audio engineer", "Creative & service", ["G10", "H04R"]),
    "photographer":       ("Photographer & filmmaker", "Creative & service", ["G03B", "H04N23", "H04N5"]),
    "fashion-designer":   ("Fashion & textile designer", "Creative & service", ["A41", "A43", "D0", "A44"]),
    "cosmetologist":      ("Cosmetologist & barber", "Creative & service", ["A45D", "A61Q"]),
    "logistics":          ("Warehouse & logistics worker", "Creative & service", ["B65", "G06Q10"]),
}


def careers_from_codes(codes):
    """Free first guess: every career with a code prefix matching the patent."""
    flat = [c.replace(" ", "") for c in codes or []]
    found = [key for key, (_, _, prefixes) in CAREERS.items()
             if any(code.startswith(p) for code in flat for p in prefixes)]
    return found[:6]


def career_menu():
    """The list shown to the scoring agent."""
    return "\n".join(f"- {key}: {label}" for key, (label, _, _) in CAREERS.items())
