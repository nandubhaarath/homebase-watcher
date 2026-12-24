"""Keyword rules for the tracker: is it tech, is it an early-careers programme, which kind, is it in the UK."""

import re

TECH = re.compile(
    r"(?i)\b(software|developer|engineer(?:ing)?|data|machine learning|\bml\b|\bai\b|artificial intelligence|"
    r"cyber|security engineer|infosec|quant(?:itative)? (?:developer|dev|engineer|technolog)|technolog(?:y|ist)|"
    r"\btech\b|cloud|infrastructure|devops|\bsre\b|site reliability|platform engineer(?:ing)?|full[- ]?stack|back[- ]?end|"
    r"front[- ]?end|computer science|computing|systems|embedded|firmware|algorithm|research engineer|"
    r"\bit\b|digital|programming|coding|robotics|autonomy|simulation)\b"
)
# these make a listing non-tech unless the title also has a strong tech word
NON_TECH = re.compile(
    r"(?i)\b(sales|marketing|human resources|\bhr\b|legal|law(?:yer)?|solicitor|paralegal|audit|tax|accounting|"
    r"accountancy|actuar|recruit(?:er|ment)|communications|public relations|\bpr\b|procurement|supply chain|"
    r"customer service|customer support|retail|store|merchandis|buying|logistics|warehouse|finance(?! technology)|financial analyst|"
    r"markets|trading(?! (?:technology|systems|engineer|developer))|investment banking|wealth|insurance|underwrit|"
    r"civil engineer|structural|mechanical|chemical|electrical engineer|manufacturing engineer|quality engineer|"
    r"design engineer(?:ing)?|product design|architect(?:ure)? (?:assistant|student)|surveying|facilities|healthcare|"
    r"nurs|pharma|sustainability|\besg\b|non[- ]investment|private equity|asset management|investment management|"
    r"equity research|electronics? engineer(?:ing)?|antenna|microwave|\brf\b|photonics|supportability)\b"
)
STRONG_TECH = re.compile(
    r"(?i)\b(software|developer|data (?:science|scientist|engineer|analyst)|machine learning|\bml\b|\bai\b|cyber|"
    r"technology|technologist|\btech\b|cloud|devops|full[- ]?stack|quant(?:itative)? (?:developer|dev|engineer)|"
    r"computer science|computing|compilers?|formal methods|programming languages?)\b"
)

# "industrial" alone isn't enough: "Industrial Engineer" is a permanent job
INDUSTRIAL = r"industrial (?:year|trainee(?:ship)?|student|undergraduate|attachment|experience)"
EARLY = re.compile(
    rf"(?i)\b(intern(?:ship)?s?|placement|{INDUSTRIAL}|year in industry|sandwich|spring (?:week|insight|programme|intern)|"
    r"insight (?:day|days|week|programme|program|event)|discovery (?:day|week|programme|program)|off[- ]cycle|"
    r"summer (?:analyst|associate|student|programme|program)|work experience|undergraduate programme|"
    r"student programme|co-?op)\b"
)
NOT_EARLY = re.compile(
    r"(?i)\b(senior|staff|principal|lead|head of|manager|director|vice president|\bvp\b|"
    r"apprentice(?:ship)?s?|degree apprentice|"
    r"experienced|graduate scheme|graduate programme|graduate engineer|graduate software|"
    r"\d\+ years)\b"
)

KINDS = [
    ("spring_week", re.compile(r"(?i)spring (?:week|insight|programme|intern)")),
    ("insight", re.compile(r"(?i)insight|discovery (?:day|week|programme|program)|open day|taster")),
    ("off_cycle", re.compile(r"(?i)off[- ]cycle")),
    # a "summer placement" is a summer internship, not a placement year
    ("internship", re.compile(r"(?i)summer (?:work )?placement")),
    (
        "placement",
        re.compile(
            rf"(?i)placement|{INDUSTRIAL}|year in industry|sandwich|12[- ]month|year[- ]long|"
            r"\b(?:9|10|11|12|13|14|15)[- ]months?\b"
        ),
    ),
    ("internship", re.compile(r"(?i)intern|summer (?:analyst|associate|student|programme|program)|co-?op")),
]
KIND_NAMES = {
    "spring_week": "Spring week",
    "insight": "Insight",
    "internship": "Internship",
    "placement": "Placement",
    "off_cycle": "Off-cycle",
}

AREAS = [
    (
        "ml_ai",
        re.compile(
            r"(?i)machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|\bllm|"
            r"computer vision|\bnlp\b|research scientist"
        ),
    ),
    ("quant_dev", re.compile(r"(?i)quant|trading (?:technology|systems)|low[- ]latency|algorithmic trading")),
    ("cyber", re.compile(r"(?i)cyber|security|infosec|penetration")),
    ("data", re.compile(r"(?i)\bdata\b|analytics|business intelligence")),
    ("cloud_infra", re.compile(r"(?i)cloud|infrastructure|devops|\bsre\b|site reliability|platform engineer|network")),
    (
        "software",
        re.compile(
            r"(?i)software|developer|engineer|full[- ]?stack|back[- ]?end|front[- ]?end|embedded|"
            r"programm"
        ),
    ),
    ("tech_programme", re.compile(r"(?i)technology|\btech\b|digital|\bit\b|computing")),
]
AREA_NAMES = {
    "ml_ai": "ML / AI",
    "quant_dev": "Quant dev",
    "cyber": "Cyber",
    "data": "Data",
    "cloud_infra": "Cloud / infra",
    "software": "Software",
    "tech_programme": "Technology",
}

UK_PLACES = re.compile(
    r"(?i)\b(united kingdom|\buk\b|u\.k\.|great britain|england|scotland|wales|northern ireland|london|birmingham|"
    r"manchester|edinburgh|glasgow|cambridge|oxford|bristol|leeds|sheffield|newcastle|nottingham|reading|"
    r"belfast|cardiff|liverpool|leicester|coventry|southampton|brighton|guildford|milton keynes|bath|york|"
    r"aberdeen|dundee|exeter|plymouth|derby|stevenage|farnborough|basingstoke|swindon|cheltenham|gloucester|"
    r"warrington|chester|preston|lancaster|norwich|ipswich|chelmsford|crawley|slough|bracknell|woking|"
    r"harlow|hatfield|luton|northampton|peterborough|wolverhampton|solihull|telford|worcester|stoke|"
    r"barrow|portsmouth|bournemouth|poole|weybridge|staines|uxbridge|canary wharf|gb|gbr)\b"
)
NON_UK_ONLY = re.compile(
    r"(?i)\b(remote \((?:us|usa|canada|india)\)|united states|usa|india|singapore|"
    r"hong kong|new york|san francisco|toronto|sydney|tokyo|bangalore|bengaluru|dublin|"
    r"paris|berlin|amsterdam|warsaw|madrid|zurich|munich)\b"
)


def is_tech(title, text=""):
    if STRONG_TECH.search(title):
        return True
    if NON_TECH.search(title):
        return False
    if TECH.search(title):
        return True
    # vague titles ("Summer Internship 2027") count if the ad itself is about tech work
    return bool(text) and len(STRONG_TECH.findall(text[:4000])) >= 3 and not NON_TECH.search(text[:600])


def is_early(title, text=""):
    if NOT_EARLY.search(title):
        return False
    return bool(EARLY.search(title))


def kind_of(title, text=""):
    for name, pattern in KINDS:
        if pattern.search(title):
            return name
    for name, pattern in KINDS:
        if pattern.search(text[:1500]):
            return name
    return "internship"


def area_of(title, text=""):
    for name, pattern in AREAS:
        if pattern.search(title):
            return name
    for name, pattern in AREAS:
        if pattern.search(text[:2000]):
            return name
    return "tech_programme"


# places abroad that share a name with a UK one
LOOKALIKES = re.compile(
    r"(?i)new york|york,? (?:pa|ny)\b|london,? (?:ontario|on|ky|oh)\b|"
    r"cambridge,? (?:ma|massachusetts)\b|birmingham,? (?:al|alabama|mi)\b|"
    r"manchester,? (?:nh|ct|vt)\b|reading,? (?:pa|ma)\b|bristol,? (?:ct|tn|va|ri)\b|"
    r"new england|new south wales|newcastle,? (?:nsw|australia)"
)


def in_uk(location, text=""):
    given = location or ""
    # "New York" or "London, Ontario" must not count as a UK place, but they still count as a location given
    location = LOOKALIKES.sub(" ", given)
    text = LOOKALIKES.sub(" ", text or "")
    if UK_PLACES.search(location):
        return True
    if given.strip() and NON_UK_ONLY.search(given):
        return False
    if given.strip() and not re.search(r"(?i)remote|hybrid|multiple|\d+ locations|various", given):
        return False
    return bool(UK_PLACES.search(text[:3000]))


def is_listing(title, location, text=""):
    """The filter every source goes through: an early-careers programme in a kind of tech role I want, in the UK."""
    from . import fields

    return is_early(title, text) and fields.why_not_wanted(title, text) is None and in_uk(location, text)


ELIGIBILITY_RULES = [
    ("no", re.compile(r"(?i)\b(master'?s|msc|mba) (?:students?|candidates?) only\b"), "Master's students only"),
    (
        "no",
        re.compile(r"(?i)\b(first[- ]year|1st[- ]year|year (?:1|one)) (?:students?|undergraduates?)(?: only)?\b"),
        "for first years",
    ),
    ("no", re.compile(r"(?i)\bfinal[- ]year (?:students?|undergraduates?) only\b"), "final years only"),
    # "penultimate year" can mean year 2 or year 3 on a four-year course, so it needs a look even if the ad
    # also offers a placement
    ("check", re.compile(r"(?i)\bpenultimate[- ]year\b"), "penultimate-year students"),
    (
        "yes",
        re.compile(r"(?i)\b(placement year|year in industry|industrial (?:placement|year)|sandwich)\b"),
        "for students taking a placement year",
    ),
    ("check", re.compile(r"(?i)\b(second[- ]year|2nd[- ]year|year (?:2|two))\b"), "mentions second years"),
]
PHD = re.compile(r"(?i)\b(phd|ph\.d|doctoral)\b")
UNDERGRAD = re.compile(r"(?i)\b(bachelor'?s?|undergrad(?:uate)?s?|bsc|b\.sc|beng|meng|bs|ba)\b")
SECOND_YEAR = re.compile(r"(?i)\b(second[- ]year|2nd[- ]year|year (?:2|two))\b|\bsecond year\b")
GRADUATING = re.compile(r"(?i)(?:graduat(?:e|es|ing|ion)|class of)\b(.{0,60})")


def graduation_year(course_years):
    """The last year in a course span like "2020-2024", or None."""
    years = re.findall(r"\b(20\d\d)\b", str(course_years or ""))
    return int(years[-1]) if years else None


def graduating_years(text, mine):
    """Years the ad says applicants should graduate in (only years near mine, so "since 2008" doesn't count)."""
    found = set()
    for m in GRADUATING.finditer(text):
        found.update(int(y) for y in re.findall(r"\b(20\d\d)\b", m.group(1)) if mine - 4 <= int(y) <= mine + 2)
    return found


def eligibility(kind, title, text="", grad_year=None):
    """('yes'|'no'|'check', why) for an undergraduate on a course with an industrial year.
    grad_year is the graduation year, if known, to read "must graduate in 2028" style rules."""
    blob = title + "\n" + text[:6000]
    # PhD programmes: a PhD in the title, or an ad that asks for a PhD and never mentions a first degree
    # ("a Bachelor's, Master's or PhD" is open to undergraduates)
    if PHD.search(title) or (PHD.search(blob) and not UNDERGRAD.search(blob)):
        return "no", "For PhD students"
    if grad_year:
        years = graduating_years(blob, grad_year)
        if years and grad_year not in years:
            shown = " or ".join(str(y) for y in sorted(years))
            return "no", f"For students graduating in {shown}"
    for verdict, pattern, why in ELIGIBILITY_RULES:
        if pattern.search(blob):
            if why == "for first years" and SECOND_YEAR.search(blob):
                return "check", "For first years, and sometimes second years"
            if verdict == "no" and kind == "spring_week" and why == "for first years":
                return "no", "Spring week for first years"
            return verdict, why[0].upper() + why[1:]
    if kind == "placement":
        return "yes", "Placement for students with an industrial year"
    if kind in ("spring_week", "insight"):
        return "check", "Early insight programmes are often first or second year only"
    return "check", "Eligibility not stated"


def keyword_fit(kind, area, eligible, priority):
    score = {"placement": 60, "internship": 55, "off_cycle": 45, "spring_week": 40, "insight": 35}.get(kind, 40)
    score += {"ml_ai": 20, "quant_dev": 18, "software": 15, "cloud_infra": 10, "data": 8, "cyber": 6, "tech_programme": 5}.get(
        area, 0
    )
    score += {"yes": 10, "check": 0, "no": -30}.get(eligible, 0)
    if priority:
        score += 5
    return max(0, min(100, score))


def programme_key(company, title):
    """Same company + same programme from two sources = one entry."""
    t = title.lower()
    t = re.sub(r"\b20\d\d(?:/\d\d)?\b", " ", t)
    t = re.sub(r"\(.*?\)|-\s*(london|uk|united kingdom|birmingham|manchester|edinburgh|glasgow|remote|hybrid).*$", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    c = re.sub(r"[^a-z0-9]+", " ", company.lower()).strip()
    return f"{c}|{t}"
