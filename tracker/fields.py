"""Which kinds of tech role the tracker shows (tick boxes in Settings), and roles it never shows.

Runs before the local AI sees a listing. Order of checks: hard drop rules (research, non-CS engineering and
hardware, non-tech business, general STEM schemes), then my "Never show" words, then the role has to be one of
the kinds I've ticked.
"""

import re

from .config import setting

# Never shown, whatever is ticked. Matched on the title.
RESEARCH = re.compile(
    r"(?i)\b(research(?:er|ers)?|r ?& ?d|formal (?:methods|verification)|verification research|phd|ph\.d|doctoral|"
    r"post[- ]?doc|masters?|msc|fellowship|academic|laboratory)\b"
)
NOT_CS_ENGINEERING = re.compile(
    r"(?i)\b(electronics|electronic(?= (?:and |& )?(?:engineer\w*|systems|design|hardware))|electrical|mechanical|civil|chemical|structural|aerospace|aeronautical|mechatronics?|"
    r"manufacturing|industrial engineer(?:ing)?|process engineer(?:ing)?|product design|design engineer(?:ing)?|"
    r"hardware|fpga|asic|pcb|\brf\b|radio frequency|antenna|microwave|photonics|analogue|analog|materials|"
    r"propulsion|thermal|quality engineer)\b"
)
NOT_TECH_BUSINESS = re.compile(
    r"(?i)\b(sales|marketing|human resources|\bhr\b|people team|legal|law|solicitor|paralegal|audit|tax|"
    r"accounting|accountancy|actuar\w*|recruit\w*|communications|public relations|procurement|supply chain|"
    r"logistics|customer (?:service|support|success)|retail|merchandis\w*|buying|finance|financial analyst|"
    r"investment banking|wealth|insurance|underwrit\w*|private equity|asset management|investment management|"
    r"equity research|sustainability|\besg\b|non[- ]investment|operations analyst|business operations|"
    r"facilities|healthcare|nurs\w*|pharma\w*|veterans?|events|nuclear|automotive)\b"
)
# Trading-floor and investing roles (traders, sales and trading, global markets, investments). Only dropped when the title names no kind of
# computing work at all, so "Trading Technology", "Markets Technology Analyst", "Quant Developer" and
# "Software Engineer - Trading Systems" at a trading firm stay.
TRADING_FLOOR = re.compile(r"(?i)\b(trader\w*|trading|investments?|investing|sales ?(?:&|and) ?trading|(?:global )?markets)\b")
# A business or industry word only rules a listing out when the title isn't clearly a computing role:
# "HR Technology" is an HR role, "Software Engineering Internship - Healthcare" is software in healthcare
CLEAR_ROLES = ("quant_dev", "ml_data", "systems", "infra", "software")

# a science, technology, engineering and maths scheme isn't a computing role
GENERAL_STEM = re.compile(r"(?i)\bstem\b")
# graduate schemes and graduate roles; "undergraduate" doesn't match
GRADUATE = re.compile(r"(?i)(?<![a-z])graduate\b(?! students?\b)")

# (key, label for Settings, on by default, title pattern). The first match names the role, so the narrower kinds
# that sit inside a broad one (test engineering inside software, data analytics inside data) come first.
FIELDS = [
    (
        "qa",
        "QA and test",
        False,
        r"\b(qa|quality assurance|test(?:ing)? (?:engineer\w*|software|systems|analyst|automation)|tester|"
        r"engineer in test|sdet)\b",
    ),
    (
        "it_support",
        "IT support and helpdesk",
        False,
        r"\b(it support|help ?desk|service desk|desktop support|it technician|it operations|end[- ]user)\b",
    ),
    (
        "business_analysis",
        "Business analysis",
        False,
        r"\b(business (?:systems )?analys\w+|change analyst|technology change|business technology)\b",
    ),
    ("product", "Product management", False, r"\b(product manage\w*|product owner|associate product)\b"),
    (
        "tech_consulting",
        "Technical consulting",
        False,
        r"\b(consult\w*|solutions? engineer\w*|sales engineer\w*|pre[- ]?sales|technology risk|tech risk|advisory)\b",
    ),
    (
        "data_science",
        "Data science and analytics",
        False,
        r"\b(data scien\w+|data analy\w+|analytics|business intelligence|insight analyst|quantitative analyst)\b",
    ),
    ("cyber", "Cyber security", False, r"\b(cyber|security|infosec|penetration|pen ?test\w*|soc analyst)\b"),
    (
        "quant_dev",
        "Quant development and trading technology",
        True,
        r"\b(quant(?:itative)? (?:developer|dev|development|engineer\w*|technolog\w+)|trading (?:technology|systems)|"
        r"trading (?:&|and) technology|low[- ]latency|algorithmic trading)\b",
    ),
    (
        "ml_data",
        "ML / AI and data engineering",
        True,
        r"\b(machine learning|ml|ai|artificial intelligence|deep learning|mlops|computer vision|nlp|llms?|"
        r"data engineer\w*|data platform)\b",
    ),
    (
        "systems",
        "Embedded and systems software",
        True,
        r"\b(embedded software|systems software|firmware|kernel|operating systems?|compilers?|linux|"
        r"windows engineer)\b",
    ),
    (
        "infra",
        "Platform, cloud, infrastructure, DevOps and SRE",
        True,
        r"\b(platform engineer\w*|cloud|devops|sre|"
        # "Infrastructure Private Equity" invests in roads and power stations
        r"infrastructure(?! (?:private equity|equity|debt|investments?|investing|funds?|finance|capital))|site reliability|networks? engineer\w*|"
        r"network reliability)\b",
    ),
    (
        "software",
        "Software engineering",
        True,
        r"\b(software|developer|development engineer|full[- ]?stack|back[- ]?end|front[- ]?end|mobile|ios|android|"
        r"web develop\w*|programmer|programming|forward deployed)\b",
    ),
    (
        "tech_programme",
        "Technology programmes (tech spring weeks, insight days, technology internships)",
        True,
        r"\b(technology|tech|technologist|computing|computer science|digital technology)\b",
    ),
]
FIELD_PATTERNS = [(key, re.compile("(?i)" + pattern)) for key, _, _, pattern in FIELDS]
LABELS = {key: label for key, label, _, _ in FIELDS}

# "Engineer" or "Systems engineer" on its own could be software or not: the ad decides
VAGUE_ENGINEER = re.compile(r"(?i)\b(?:systems )?engineer(?:ing)?\b")
SOFTWARE_WORDS = re.compile(
    r"(?i)\b(software|code|coding|programming|python|java|c\+\+|c#|golang|rust|typescript|javascript|linux|"
    r"unix|kubernetes|docker|cloud|backend|frontend|distributed systems|algorithms?|data structures|git|"
    r"apis?|microservices|databases?|sql)\b"
)
OTHER_ENGINEERING_WORDS = re.compile(
    r"(?i)\b(requirements|mbse|sysml|mechanical|electronics?|electrical|hardware|manufacturing|cad|"
    r"through[- ]life|lifecycle|stakeholders?|verification and validation|v&v|integration and test|"
    r"systems engineering|safety case|reliability engineering|ilities|rams|simulink)\b"
)


def field_on(key):
    default = next(on for k, _, on, _ in FIELDS if k == key)
    return bool(setting("tracker_fields", key, default))


def never_show():
    """My own words for roles to hide, from Settings (comma separated)."""
    words = setting("tracker", "never_show", "")
    if isinstance(words, str):
        words = words.split(",")
    return [w.strip() for w in words if w.strip()]


def never_show_hit(title, text=""):
    """The first "Never show" entry the listing matches. A one-word entry only checks the title, because single
    words ("PhD") turn up in ads for roles that are fine ("open to undergraduates, Master's or PhD students").
    A phrase ("formal methods") also checks the start of the ad."""
    for word in never_show():
        if word_matches(word, title, text):
            return word
    return None


def word_matches(word, title, text=""):
    pattern = re.compile(r"(?i)(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])")
    return bool(pattern.search(title) or (" " in word and pattern.search(text[:1500])))


def field_of(title, text=""):
    """Which kind of role this is (a key from FIELDS), or None if it doesn't read as a computing role."""
    for key, pattern in FIELD_PATTERNS:
        if pattern.search(title):
            return key
    if VAGUE_ENGINEER.search(title):
        # a plain "Engineer" title: software if the ad talks more about software than other engineering,
        # and kept for the fit score to judge when there's no ad text to read
        if not text.strip():
            return "software"
        sw, other = len(SOFTWARE_WORDS.findall(text[:6000])), len(OTHER_ENGINEERING_WORDS.findall(text[:6000]))
        return "software" if sw > other else None
    # a vague title ("Summer Internship 2027"): if the ad is clearly about computing work (at least three
    # mentions), the kind it mentions most
    counts = {key: len(pattern.findall(text[:4000])) for key, pattern in FIELD_PATTERNS}
    best = max(counts, key=counts.get)
    return best if sum(counts.values()) >= 3 and counts[best] else None


def why_not_wanted(title, text=""):
    """None if the listing is a kind of role I want, else the reason in plain words."""
    clear_role = any(pattern.search(title) for key, pattern in FIELD_PATTERNS if key in CLEAR_ROLES)
    any_role = any(pattern.search(title) for _, pattern in FIELD_PATTERNS)
    for pattern, why in (
        (RESEARCH, "research or postgraduate role"),
        (NOT_CS_ENGINEERING, "not a software role (hardware or other engineering)"),
        (NOT_TECH_BUSINESS, "not a tech role"),
        (GENERAL_STEM, "general STEM scheme, not a computing role"),
        (GRADUATE, "graduate role"),
        (TRADING_FLOOR, "trading, markets or investing role, not tech"),
    ):
        m = pattern.search(title)
        if m and not (pattern is NOT_TECH_BUSINESS and clear_role) and not (pattern is TRADING_FLOOR and any_role):
            return f'{why} ("{m.group(0)}")'
    hit = never_show_hit(title, text)
    if hit:
        return f'matches "{hit}" in your never-show list'
    key = field_of(title, text)
    if key is None:
        return "doesn't read as a computing role"
    if not field_on(key):
        return f"{LABELS[key]} is switched off in Settings"
    return None


# words that say what kind of programme a listing is, not what the work is
PROGRAMME_WORDS = re.compile(
    r"(?i)(summer|spring|autumn|winter|off[- ]cycle|industrial|placements?|internships?|interns?|insight|week|"
    r"days?|programmes?|programs?|year|in|industry|start|starting|students?|undergraduates?|trainee|early|"
    r"careers?|opportunit\w+|the|a|an|and|&|for|of|to|at|with|uk|london|\d{2,4})"
)


def suggest_rule(title):
    """A "Never show" phrase for roles like this one: the words in the title that say what the work is, kept
    exactly as written so the rule matches the title, without programme words, the year or the place.
    None if nothing specific is left."""
    title = re.sub(r"\([^)]*\)", " ", title)  # "(2027 start)", "(London)"
    parts = re.split(r"\s[-–—|:]\s", title)  # "Data Analyst - Summer Internship 2027"
    # the part that names a kind of work comes first ("Customer and Digital - Data Science Internship")
    parts.sort(key=lambda part: not any(pattern.search(part) for _, pattern in FIELD_PATTERNS))
    for part in parts:
        words = re.findall(r"[A-Za-z0-9&+#./']+", part)
        while words and PROGRAMME_WORDS.fullmatch(words[0]):
            words.pop(0)
        while words and PROGRAMME_WORDS.fullmatch(words[-1]):
            words.pop()
        words = words[:4]
        while words and PROGRAMME_WORDS.fullmatch(words[-1]):
            words.pop()
        if words:
            return " ".join(words)
    return None
