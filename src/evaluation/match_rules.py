"""Matching rules that decide whether a job actually fits a candidate.

Used by the heuristic scorer. Each check returns a small result with a human-readable reason, so the
dashboard can explain why a job scored the way it did:

- clean_job_text:        strip HTML and entities from scraped descriptions
- language_fit:          the job's primary programming language(s) vs the candidate's
- weighted_skill_match:  skills in common, with generic tools (Git, Agile, CI/CD...) worth much less
- title_fit:             target titles vs job title, ignoring generic words like "engineer"
- location_fit:          "US only" / "must reside in the EU" / work-authorization restrictions vs where
                         the candidate lives and wants to work
- role_type_fit:         people-management roles for candidates who don't target them
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------------
# Text
# --------------------------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")


_MOJIBAKE_RE = re.compile("[\u00c2\u00c3\u00e2][\u0080-\u00bf\u2018-\u203a\u20ac]")


def fix_mojibake(text: str) -> str:
    """Repair UTF-8 text that was decoded as Latin-1/cp1252 ("â\x80\x93" or "Ã©" instead of "–" / "é")."""
    if not text or not _MOJIBAKE_RE.search(text):
        return text
    for enc in ("latin-1", "cp1252"):
        try:
            return text.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return text


def clean_job_text(raw: str) -> str:
    text = html.unescape(_TAG_RE.sub(" ", raw or ""))
    return re.sub(r"\s+", " ", fix_mojibake(text)).strip()


def _has(pattern: str, text: str, flags=re.I) -> bool:
    return re.search(pattern, text, flags) is not None


def _count(pattern: str, text: str, flags=re.I) -> int:
    return len(re.findall(pattern, text, flags))


# --------------------------------------------------------------------------------------------
# Programming languages
# --------------------------------------------------------------------------------------------

# family -> regex matching the language or a framework that implies it
LANGUAGE_FAMILIES: dict[str, str] = {
    "python": r"\bpython\b|\bdjango\b|\bfastapi\b|\bflask\b",
    "java": r"\bjava\b(?!\s*script)|\bspring(?:\s*boot)?\b|\bhibernate\b|\bjvm\b",
    "kotlin": r"\bkotlin\b",
    "javascript": r"\bnode\.?js\b|\bnode\s+js\b|\bnestjs\b|\bnest\.js\b|\bexpress\.?js\b|\bjavascript\b|\btypescript\b",
    "go": r"\bgolang\b",
    "csharp": r"(?<![\w+#])c#(?![\w+#])|\.net\b|\basp\.net\b|\bdotnet\b",
    "php": r"\bphp\b|\blaravel\b|\bsymfony\b",
    "ruby": r"\bruby\b|\brails\b",
    "rust": r"\brust\b(?!\s*belt)",
    "scala": r"\bscala\b",
    "cpp": r"(?<![\w+#])c\+\+(?![\w+#])",
    "swift": r"\bswift\b",
    "elixir": r"\belixir\b",
}
# "Go" is too ambiguous in prose; only trust it in a job title ("Go Developer", "Backend (Go)").
_GO_TITLE_RE = re.compile(r"(?<![\w-])Go(?![\w-])")

_FAMILY_LABEL = {"python": "Python", "java": "Java", "kotlin": "Kotlin", "javascript": "JavaScript/Node.js",
                 "go": "Go", "csharp": "C#/.NET", "php": "PHP", "ruby": "Ruby", "rust": "Rust", "scala": "Scala",
                 "cpp": "C++", "swift": "Swift", "elixir": "Elixir"}


def languages_in(text: str) -> dict[str, int]:
    return {fam: n for fam, pat in LANGUAGE_FAMILIES.items() if (n := _count(pat, text))}


def candidate_languages(skills: list[str]) -> set[str]:
    joined = " , ".join(skills)
    fams = set(languages_in(joined))
    if re.search(r"(?<![\w-])go(?![\w-])", joined, re.I):
        fams.add("go")
    return fams


@dataclass
class LanguageFit:
    job_primary: set[str] = field(default_factory=set)
    source: str = ""          # "title" or "description"
    mismatch: bool = False    # hard: the candidate's languages are not wanted at all
    partial: bool = False     # soft: another language is primary, but the candidate's is accepted/mentioned
    match: bool = False       # the job's primary language is one the candidate uses
    reason: str = ""


def language_fit(title: str, text: str, cand_langs: set[str], non_tech_candidate: bool = False) -> LanguageFit:
    """The job's primary language(s): named in the title, or clearly dominant in the description."""
    title_langs = set(languages_in(title))
    if _GO_TITLE_RE.search(title):
        title_langs.add("go")
    counts = languages_in(text)
    if title_langs:
        primary, source = title_langs, "title"
    else:
        if not counts:
            return LanguageFit()
        top = max(counts.values())
        # dominant = at least 2 mentions and at least half as frequent as the most mentioned language
        primary = {f for f, n in counts.items() if n >= 2 and n >= top / 2}
        source = "description"
        if not primary:
            return LanguageFit()

    if not cand_langs:
        if non_tech_candidate:
            # e.g. an accountant and a "Senior Data Engineer (Python)" role
            wanted = "/".join(sorted(_FAMILY_LABEL[f] for f in primary))
            return LanguageFit(primary, source, mismatch=True, reason=f"🔴 Programming role ({wanted})")
        return LanguageFit(primary, source)
    if primary & cand_langs:
        return LanguageFit(primary, source, match=True)
    wanted = "/".join(sorted(_FAMILY_LABEL[f] for f in primary))
    # "...Go, Python, Ruby, or another backend language": the candidate's language is accepted.
    if source == "description" and set(counts) & cand_langs:
        return LanguageFit(primary, source, partial=True,
                           reason=f"🟠 Main stack is {wanted} (your language is listed as an alternative)")
    return LanguageFit(primary, source, mismatch=True, reason=f"🔴 Language mismatch: role needs {wanted}")


# --------------------------------------------------------------------------------------------
# Skills
# --------------------------------------------------------------------------------------------

# Present in most tech job ads: sharing them says little about fit.
GENERIC_SKILLS = {
    "git", "github", "gitlab", "agile", "scrum", "jira", "ci/cd", "rest api", "restful apis", "microservices",
    "sql", "linux", "unit testing", "clean code", "design patterns", "solid principles", "tdd",
    "test-driven development", "bash", "html", "css", "json", "devops", "cloud computing", "system architecture",
}
# Widespread infrastructure: some signal, less than a framework or a specialised tool.
COMMON_SKILLS = {"docker", "aws", "gcp", "azure", "kubernetes", "postgresql", "mysql", "redis", "javascript"}

SPECIFIC_POINTS, COMMON_POINTS, GENERIC_POINTS = 7.0, 3.0, 1.0
MAX_SKILL_POINTS = 40.0


def skill_points(skill_lower: str) -> float:
    if skill_lower in GENERIC_SKILLS:
        return GENERIC_POINTS
    if skill_lower in COMMON_SKILLS:
        return COMMON_POINTS
    return SPECIFIC_POINTS


def skill_in_text(skill: str, text_lower: str) -> bool:
    return re.search(rf"(?<![\w+#.-]){re.escape(str(skill).lower())}s?(?![\w+#])", text_lower) is not None


def weighted_skill_match(matched_lower: list[str]) -> float:
    return min(MAX_SKILL_POINTS, sum(skill_points(s) for s in matched_lower))


# --------------------------------------------------------------------------------------------
# Titles & role type
# --------------------------------------------------------------------------------------------

_GENERIC_TITLE_WORDS = {
    "engineer", "engineering", "developer", "development", "software", "senior", "junior", "lead", "sr", "jr",
    "mid", "level", "staff", "principal", "specialist", "programmer", "remote", "the", "and", "of", "for",
    "ii", "iii", "iv", "consultant", "expert", "professional", "role", "position", "team", "web",
    "confirmed", "experienced", "h/f", "f/h", "m/f", "w/m", "cdi", "cdd", "intern",
}


# French (and a few other) job-title words -> the English word used in most profiles.
_TITLE_SYNONYMS = (
    ("expert-comptable", "accountant"), ("expert comptable", "accountant"), ("comptable", "accountant"),
    ("contrôleur de gestion", "financial controller"), ("controleur de gestion", "financial controller"),
    ("contrôleur", "controller"), ("fiscaliste", "tax specialist"), ("auditeur", "auditor"), ("auditrice", "auditor"),
    ("juriste", "legal counsel"), ("avocat", "lawyer"), ("infirmière", "nurse"), ("infirmier", "nurse"),
    ("enseignante", "teacher"), ("enseignant", "teacher"), ("professeur", "teacher"), ("formateur", "trainer"),
    ("formatrice", "trainer"), ("chef de projet", "project manager"), ("commerciale", "sales"),
    ("commercial", "sales"), ("acheteuse", "buyer"), ("acheteur", "buyer"), ("recruteur", "recruiter"),
    ("chargé de recrutement", "recruiter"), ("chargée de recrutement", "recruiter"), ("analyste", "analyst"),
    ("technicienne", "technician"), ("technicien", "technician"), ("assistante", "assistant"),
    ("responsable marketing", "marketing manager"), ("marketing digital", "digital marketing"),
    ("graphiste", "graphic designer"), ("logisticien", "logistics"), ("pharmacien", "pharmacist"),
    ("confirmée", "confirmed"), ("confirmé", "confirmed"), ("expérimenté", "experienced"),
)


def _norm_title(t: str) -> str:
    t = t.lower()
    for a, b in _TITLE_SYNONYMS:
        t = t.replace(a, b)
    for a, b in (("entwickler", "developer"), ("développeur", "developer"), ("developpeur", "developer"),
                 ("desarrollador", "developer"), ("desenvolvedor", "developer"), ("ingénieur", "engineer"),
                 ("ingenieur", "engineer"), ("full-stack", "fullstack"), ("full stack", "fullstack"),
                 ("back-end", "backend"), ("back end", "backend"), ("front-end", "frontend"),
                 ("front end", "frontend"), ("node.js", "nodejs"), ("node js", "nodejs")):
        t = t.replace(a, b)
    return t


def _title_words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#.]+", t) if len(w) > 1}


def title_fit(job_title: str, target_titles: list[str]) -> tuple[int, str]:
    """0-35 points. A shared generic word ("engineer") is not a title match; the specialisation must match."""
    jt = _norm_title(job_title)
    jt_words = _title_words(jt)
    best, best_target = 0, ""
    for target in target_titles or []:
        tt = _norm_title(target)
        if tt and tt in jt:
            return 35, target
        specific = _title_words(tt) - _GENERIC_TITLE_WORDS
        if not specific:
            continue
        hit = len(specific & jt_words) / len(specific)
        points = 30 if hit == 1 else int(20 * hit)
        if points > best:
            best, best_target = points, target
    return best, best_target


_MANAGEMENT_TITLE_RE = re.compile(
    r"\b(manager|head of|director|directeur|directrice|vp|vice president|cto|cfo|ceo|coo|chief \w+ officer|"
    r"gerente|responsable d'équipe|team lead(?:er)?)\b", re.I)
# "Account Manager", "Product Manager", "Marketing Manager"... are not people-management by themselves
_IC_MANAGER_RE = re.compile(r"\b(account|product|project|marketing|community|brand|content|category|office|"
                            r"property|case|program|social media|digital|sales|customer success)\s+manager\b", re.I)


def is_management_role(title: str) -> bool:
    t = title or ""
    if _IC_MANAGER_RE.search(t) and not re.search(r"\b(head of|director|vp|chief \w+ officer|engineering manager)\b", t, re.I):
        return False
    return bool(_MANAGEMENT_TITLE_RE.search(t))


def wants_management(target_titles: list[str]) -> bool:
    return any(_MANAGEMENT_TITLE_RE.search(t or "") for t in target_titles or [])


# --------------------------------------------------------------------------------------------
# Location eligibility
# --------------------------------------------------------------------------------------------

# Every place a candidate or a job can be in, with the broader zones it belongs to.
_PLACE_TAGS: dict[str, set[str]] = {}


def _add(tags: set[str], *names: str) -> None:
    for n in names:
        _PLACE_TAGS[n] = tags | {names[0]}


_EU = {"europe", "eu", "emea"}
_add(_EU, "france", "paris", "lyon", "toulouse", "marseille", "lille", "bordeaux", "nantes")
_add(_EU, "germany", "deutschland", "berlin", "munich", "münchen", "hamburg", "frankfurt", "cologne", "köln")
_add(_EU, "spain", "españa", "madrid", "barcelona", "valencia", "seville")
_add(_EU, "portugal", "lisbon", "lisboa", "porto")
_add(_EU, "netherlands", "amsterdam", "rotterdam", "utrecht", "eindhoven")
_add(_EU, "belgium", "brussels", "bruxelles", "antwerp")
_add(_EU, "italy", "italia", "milan", "milano", "rome", "roma")
_add(_EU, "ireland", "dublin")
_add(_EU, "poland", "warsaw", "krakow")
_add(_EU, "sweden", "stockholm")
_add(_EU, "denmark", "copenhagen")
_add(_EU, "finland", "helsinki")
_add(_EU, "austria", "vienna", "wien")
_add(_EU, "romania", "bucharest")
_add(_EU, "czechia", "czech republic", "prague")
_add(_EU, "luxembourg")
_add({"europe", "emea"}, "uk", "united kingdom", "england", "london", "manchester", "edinburgh")
_add({"europe", "emea"}, "switzerland", "zurich", "geneva", "basel")
_add({"europe", "emea"}, "norway", "oslo")
_MENA = {"mena", "emea", "africa"}
_add(_MENA, "morocco", "maroc", "casablanca", "rabat", "marrakech", "tanger", "tangier", "fes", "agadir")
_add(_MENA, "tunisia", "tunis")
_add(_MENA, "algeria", "algiers")
_add(_MENA, "egypt", "cairo")
_add({"mena", "emea", "middle east"}, "uae", "united arab emirates", "dubai", "abu dhabi")
_add({"mena", "emea", "middle east"}, "saudi arabia", "riyadh", "jeddah")
_add({"mena", "emea", "middle east"}, "qatar", "doha")
_add({"africa", "emea"}, "nigeria", "lagos")
_add({"africa", "emea"}, "kenya", "nairobi")
_add({"africa", "emea"}, "senegal", "dakar")
_add({"africa", "emea"}, "south africa", "cape town", "johannesburg")
_NA = {"north america", "americas"}
_add(_NA, "us", "usa", "u.s.", "u.s.a.", "united states", "united states of america", "america", "new york",
     "san francisco", "seattle", "austin", "boston", "chicago", "los angeles", "denver", "california", "texas")
_add(_NA, "canada", "toronto", "vancouver", "montreal")
_LATAM = {"latam", "latin america", "americas"}
_add(_LATAM, "brazil", "brasil", "são paulo", "sao paulo")
_add(_LATAM, "mexico", "méxico", "mexico city")
_add(_LATAM, "argentina", "buenos aires")
_add(_LATAM, "colombia", "bogotá", "bogota")
_add(_LATAM, "chile", "santiago")
for _zone, _tags in {"europe": {"europe", "emea"}, "eu": {"europe", "eu", "emea"}, "emea": {"emea"},
                     "asia": {"asia", "apac"}, "apac": {"apac", "asia"}, "latam": {"latam", "americas"},
                     "latin america": {"latam", "americas"}, "north america": {"north america", "americas"},
                     "africa": {"africa", "emea"}, "middle east": {"middle east", "mena", "emea"},
                     "mena": {"mena", "emea"}}.items():
    _PLACE_TAGS[_zone] = _tags
_APAC = {"apac", "asia"}
_add(_APAC, "india", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai")
_add(_APAC, "singapore")
_add(_APAC, "japan", "tokyo")
_add(_APAC, "australia", "sydney", "melbourne")

# Zone names a restriction can use, normalised.
_ZONE_ALIASES = {
    "us": "us", "u.s.": "us", "usa": "us", "u.s.a.": "us", "united states": "us", "america": "us",
    "uk": "uk", "united kingdom": "uk", "eu": "europe", "europe": "europe", "european union": "europe",
    "emea": "emea", "latam": "latam", "latin america": "latam", "south america": "latam", "apac": "apac",
    "north america": "north america", "canada": "canada", "germany": "germany", "france": "france",
    "spain": "spain", "portugal": "portugal", "netherlands": "netherlands", "poland": "poland",
    "india": "india", "brazil": "brazil", "mexico": "mexico", "morocco": "morocco", "ireland": "ireland",
}
_ZONE_RE = "|".join(sorted((re.escape(z) for z in _ZONE_ALIASES), key=len, reverse=True))
_US_STATE_RE = re.compile(r",\s*(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b")

_RESTRICTION_PATTERNS = [
    # "US Only", "USA only", "Remote - US only", "EU residents only"
    rf"\b({_ZONE_RE})\b\s*[-–(]?\s*(?:based\s+)?(?:residents?\s+|citizens?\s+|candidates?\s+)?only\b",
    # "must be based in / located in / reside in the US"
    rf"\bmust\s+(?:be\s+)?(?:currently\s+)?(?:based|located|residing|reside|live|living)\s+(?:in|within)\s+(?:the\s+)?({_ZONE_RE})\b",
    # "only open to candidates in the US", "only hiring in Europe"
    rf"\bonly\s+(?:open\s+to|hiring|accepting|considering)\s+(?:candidates\s+|applicants\s+|people\s+)?(?:based\s+|located\s+|residing\s+)?(?:in|from|within)\s+(?:the\s+)?({_ZONE_RE})\b",
    # "must be authorized to work in the US", "legally eligible to work in the UK"
    rf"\b(?:authori[sz]ed|eligible|authori[sz]ation|right)\s+to\s+work\s+in\s+(?:the\s+)?({_ZONE_RE})\b",
]
# In a location field, "Remote (US)" / "Remote - Canada" is itself a restriction.
_LOCATION_FIELD_ZONE_RE = re.compile(rf"\bremote\b\s*[-–(,/]\s*({_ZONE_RE})\b\)?", re.I)


_BROAD_ZONES = {"europe", "eu", "emea", "mena", "africa", "middle east", "north america", "americas", "latam",
                "latin america", "apac", "asia"}


def place_tags(location: str) -> set[str]:
    """Zones a free-text location belongs to: {'morocco', 'mena', 'emea', 'africa'} for 'Casablanca, Morocco'."""
    low = (location or "").lower()
    tags: set[str] = set()
    for name, t in _PLACE_TAGS.items():
        if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", low):
            tags |= t
    if _US_STATE_RE.search(location or ""):
        tags |= _PLACE_TAGS["us"]
    return tags


def _zone_contains(zone: str, cand_tags: set[str]) -> bool:
    if zone in ("us",):
        return "us" in cand_tags
    if zone == "uk":
        return "uk" in cand_tags
    return zone in cand_tags


def job_restrictions(location: str, text: str) -> set[str]:
    zones: set[str] = set()
    for pat in _RESTRICTION_PATTERNS:
        for m in re.finditer(pat, f"{location} . {text}", re.I):
            zones.add(_ZONE_ALIASES[m.group(1).lower()])
    for m in _LOCATION_FIELD_ZONE_RE.finditer(location or ""):
        zones.add(_ZONE_ALIASES[m.group(1).lower()])
    return zones


# Zones a remote employer in one region often also hires from (time-zone overlap).
_NEIGHBOUR_ZONES = {
    "mena": {"europe", "eu"},
    "europe": {"mena"},
    "latam": {"north america"},
    "north america": {"latam"},
}


def _home_zone(cand_tags: set[str]) -> str:
    for zone in ("mena", "europe", "latam", "north america", "apac", "africa"):
        if zone in cand_tags:
            return zone
    return ""


@dataclass
class LocationFit:
    eligible: bool = True
    penalty: int = 0
    reason: str = ""


def location_fit(*, location: str, text: str, is_remote: bool, visa_category: str,
                 candidate_location: str, target_locations: list[str]) -> LocationFit:
    cand_tags = place_tags(candidate_location)
    if not cand_tags:
        return LocationFit()  # we don't know where the candidate is: don't guess

    restrictions = job_restrictions(location, text)
    sponsored = visa_category in ("sponsored", "relocation")
    if restrictions and not any(_zone_contains(z, cand_tags) for z in restrictions):
        if sponsored and not is_remote:
            return LocationFit(True, 10, "✈️ Located elsewhere, but visa/relocation offered")
        where = ", ".join(sorted(z.upper() if len(z) <= 3 else z.title() for z in restrictions))
        return LocationFit(False, 0, f"📍 Not eligible: restricted to {where}")

    if is_remote or re.search(r"\bremote\b|anywhere|worldwide", location or "", re.I):
        # Job boards put the allowed region of a remote job in the location field ("Asia", "United States").
        if re.search(r"anywhere|worldwide|global", location or "", re.I):
            return LocationFit()
        zone_tags = place_tags(location)
        # "Europe" is tagged {europe, emea}; only the specific zone counts, else Morocco would match via EMEA.
        zone_tags = (zone_tags - {"emea", "americas"}) or zone_tags
        if not zone_tags or zone_tags & cand_tags:
            return LocationFit()
        if zone_tags & _NEIGHBOUR_ZONES.get(_home_zone(cand_tags), set()):
            return LocationFit(True, 10, f"📍 Remote within {location.strip()} (neighbouring region: check eligibility)")
        return LocationFit(False, 0, f"📍 Not eligible: remote only within {location.strip()}")

    # On-site / hybrid job: is it where the candidate is, or somewhere they said they'd go?
    job_tags = place_tags(location)
    if not job_tags or job_tags & (cand_tags - _BROAD_ZONES):
        return LocationFit()  # unknown place, or the candidate's own country/city
    wanted = set()
    for t in target_locations or []:
        wanted |= place_tags(t) | ({t.lower()} if t else set())
    wanted.discard("remote")
    if job_tags & wanted:
        return LocationFit(True, 0 if sponsored else 5, "" if sponsored else "🧳 On-site abroad (in your target locations)")
    if sponsored:
        return LocationFit(True, 0, "✈️ On-site abroad with visa/relocation support")
    return LocationFit(True, 25, "🧳 On-site abroad, outside your target locations")
