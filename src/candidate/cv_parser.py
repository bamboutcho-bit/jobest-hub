"""Generic CV parsing: turns any candidate's CV text into structured profile fields.

Nothing here is specific to one person. The pipeline is:

1. Split the CV into sections (summary, experience, education, skills, languages, ...) by headings
   in English or French.
2. Rule-based extraction of contact details, header title, location, dated experience entries,
   highest degree and spoken languages.
3. Skill extraction against the shared taxonomy, weighted by sublinear term frequency, with extra
   weight for skills that appear in experience bullets (used, not just listed).
4. Role inference with a nearest-centroid classifier: the candidate's skill vector is compared by
   cosine similarity with a weighted skill prototype per role. Roles the CV states as targets and
   titles actually held are ranked first.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date
from typing import Any

# --------------------------------------------------------------------------------------------
# Section detection
# --------------------------------------------------------------------------------------------

from src.candidate.domains import DOMAIN_LABELS, DOMAIN_TAXONOMY, ROLE_WORDS_GENERAL, SUPPORTING_DOMAINS

_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "summary": ("summary", "profile", "professional summary", "about", "about me", "objective",
                "career objective", "profil", "résumé", "resume", "à propos"),
    "experience": ("experience", "work experience", "professional experience", "employment",
                   "employment history", "work history", "career history", "expérience",
                   "expériences", "expérience professionnelle", "expériences professionnelles",
                   "parcours professionnel", "career", "professional background", "stages", "internships"),
    "education": ("education", "academic background", "qualifications", "formation", "formations",
                  "diplômes", "études", "education & training"),
    "skills": ("skills", "technical skills", "core skills", "key skills", "competencies",
               "technologies", "tech stack", "compétences", "compétences techniques", "compétences clés",
               "professional skills", "hard skills", "soft skills", "tools", "software", "outils",
               "logiciels", "expertise", "areas of expertise", "domaines de compétence", "savoir-faire",
               "skills & tools", "compétences professionnelles", "informatique"),
    "languages": ("languages", "language skills", "langues", "spoken languages"),
    "certifications": ("certifications", "certificates", "certification", "licenses & certifications"),
    "projects": ("projects", "personal projects", "projets"),
    "interests": ("interests", "hobbies", "centres d'intérêt", "loisirs"),
}
_HEADING_TO_SECTION = {alias: sec for sec, aliases in _SECTION_ALIASES.items() for alias in aliases}


def _norm_heading(line: str) -> str:
    return re.sub(r"[\s:•\-–—|#*_]+$", "", re.sub(r"^[\s•\-–—|#*_]+", "", line)).strip().lower()


def split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Return (header_lines, {section: lines}). A heading is a short line that is only a known title."""
    header: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        key = _norm_heading(line)
        if len(line) <= 45 and key in _HEADING_TO_SECTION:
            current = _HEADING_TO_SECTION[key]
            sections.setdefault(current, [])
            continue
        if current is None:
            header.append(line)
        else:
            sections[current].append(line)
    return header, sections


# --------------------------------------------------------------------------------------------
# Contact & header
# --------------------------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# A phone number needs a + prefix or at least 8 digits, and must not look like a date range.
_PHONE_RE = re.compile(r"(?<![\w/])(\+\d[\d\s().-]{7,18}\d|\(?0\d[\d\s().-]{7,14}\d)(?![\w/])")
_LINKEDIN_RE = re.compile(r"linkedin\.com/in/[A-Za-z0-9_%-]+", re.I)
_GITHUB_RE = re.compile(r"github\.com/[A-Za-z0-9_-]+", re.I)
_URL_HINT = re.compile(r"(https?://|www\.|\.com|\.io|\.dev|/in/)", re.I)

_ROLE_WORDS = (
    "engineer", "developer", "programmer", "architect", "scientist", "analyst", "designer",
    "manager", "consultant", "administrator", "specialist", "lead", "devops", "sre", "intern",
    "technician", "tester", "qa", "ingénieur", "développeur", "developpeur", "chef de projet",
    "data", "product owner", "scrum master", "cto", "head of",
) + ROLE_WORDS_GENERAL

_COUNTRIES = (
    "morocco", "maroc", "france", "germany", "deutschland", "spain", "españa", "portugal", "italy",
    "netherlands", "belgium", "switzerland", "united kingdom", "uk", "ireland", "united states",
    "usa", "canada", "tunisia", "algeria", "egypt", "uae", "united arab emirates", "saudi arabia",
    "qatar", "senegal", "nigeria", "kenya", "india", "pakistan", "turkey", "poland", "romania",
    "sweden", "norway", "denmark", "finland", "austria", "luxembourg", "australia", "singapore",
    "japan", "brazil", "mexico",
)


def _looks_like_name(line: str) -> bool:
    if any(ch.isdigit() for ch in line) or "@" in line or _URL_HINT.search(line) or "|" in line:
        return False
    words = [w for w in re.split(r"\s+", line.strip()) if w]
    if not 2 <= len(words) <= 4:
        return False
    if any(w.lower().strip(",.") in _ROLE_WORDS for w in words):
        return False
    return all(re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ'’.-]+", w) and w[0].isupper() for w in words)


def _split_segments(lines: list[str]) -> list[str]:
    return [seg.strip() for line in lines for seg in re.split(r"\s*[|•·]\s*", line) if seg.strip()]


def _extract_location(header_lines: list[str]) -> str:
    for seg in _split_segments(header_lines[:6]):
        low = seg.lower()
        if "@" in seg or _URL_HINT.search(seg) or any(ch.isdigit() for ch in seg):
            continue
        if any(w in low for w in ("open to", "remote", "relocat", "available")):
            continue
        if any(re.search(rf"\b{re.escape(c)}\b", low) for c in _COUNTRIES) and len(seg) <= 60:
            # "Data Engineer, Berlin, Germany" -> drop the comma-parts that are a job title
            parts = [p.strip() for p in seg.split(",") if p.strip()]
            parts = [p for p in parts if not any(re.search(rf"\b{re.escape(w)}\b", p.lower()) for w in _ROLE_WORDS)]
            if parts:
                return ", ".join(parts)
        if re.fullmatch(r"[A-ZÀ-Ö][\wÀ-ÿ'’ -]+,\s*[A-ZÀ-Ö][\wÀ-ÿ'’ -]+", seg) and len(seg) <= 50:
            return seg
    return ""


def _extract_title(header_lines: list[str], name: str) -> str:
    for seg in _split_segments(header_lines[:5]):
        if seg == name or "@" in seg or _URL_HINT.search(seg):
            continue
        if any(re.search(rf"\b{re.escape(w)}\b", seg.lower()) for w in _ROLE_WORDS):
            return seg[:120]
    return ""


# --------------------------------------------------------------------------------------------
# Dates & experience
# --------------------------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "january": 1, "janvier": 1, "janv": 1, "feb": 2, "february": 2, "février": 2,
    "fevrier": 2, "févr": 2, "fev": 2, "mar": 3, "march": 3, "mars": 3, "apr": 4, "april": 4,
    "avril": 4, "avr": 4, "may": 5, "mai": 5, "jun": 6, "june": 6, "juin": 6, "jul": 7,
    "july": 7, "juillet": 7, "juil": 7, "aug": 8, "august": 8, "août": 8, "aout": 8, "sep": 9,
    "sept": 9, "september": 9, "septembre": 9, "oct": 10, "october": 10, "octobre": 10,
    "nov": 11, "november": 11, "novembre": 11, "dec": 12, "december": 12, "décembre": 12,
    "decembre": 12, "déc": 12,
}
_MONTH_RE = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_DATE_RE = rf"(?:(?:{_MONTH_RE})\.?\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
_PRESENT_RE = r"(?:present|current|now|today|aujourd'hui|à ce jour|actuel(?:lement)?|ongoing)"
_RANGE_RE = re.compile(rf"({_DATE_RE})\s*(?:-|–|—|to|à|au|until)\s*({_DATE_RE}|{_PRESENT_RE})", re.I)


def _parse_date(token: str, *, end: bool, today: date) -> tuple[int, int] | None:
    t = token.strip().lower().rstrip(".")
    if re.fullmatch(_PRESENT_RE, t, re.I):
        return today.year, today.month
    m = re.fullmatch(rf"({_MONTH_RE})\.?\s+(\d{{4}})", t, re.I)
    if m:
        return int(m.group(2)), _MONTHS[m.group(1).lower()]
    m = re.fullmatch(r"(\d{1,2})/(\d{4})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    if re.fullmatch(r"\d{4}", t):
        return int(t), (12 if end else 1)
    return None


def _months_between(start: tuple[int, int], end: tuple[int, int]) -> int:
    return max(0, (end[0] - start[0]) * 12 + (end[1] - start[1]) + 1)


def _experience_entries(lines: list[str], today: date) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for line in lines:
        m = _RANGE_RE.search(line)
        if not m:
            continue
        start = _parse_date(m.group(1), end=False, today=today)
        end = _parse_date(m.group(2), end=True, today=today)
        if not start or not end or end < start or start[0] < 1960:
            continue
        head = line[:m.start()].strip(" ,;|-–—()")
        parts = [p.strip(" ,") for p in re.split(r"\s+(?:—|–|-|@|at|chez)\s+|\s*\|\s*|,\s+", head, maxsplit=1) if p.strip()]
        role = parts[0] if parts else head
        company = parts[1] if len(parts) > 1 else ""
        entries.append({
            "role": role[:120],
            "company": company[:120],
            "start": f"{start[0]:04d}-{start[1]:02d}",
            "end": "present" if re.search(_PRESENT_RE, m.group(2), re.I) else f"{end[0]:04d}-{end[1]:02d}",
            "months": _months_between(start, end),
            "_span": (start, end),
        })
    return entries


def _total_experience_years(entries: list[dict[str, Any]]) -> float:
    """Years covered by the union of all dated roles (overlapping jobs are not double counted)."""
    spans = sorted(e["_span"] for e in entries)
    merged: list[list[tuple[int, int]]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return sum(_months_between(s, e) for s, e in merged) / 12.0


_CLAIMED_YEARS_RE = re.compile(
    r"(\d{1,2})\+?\s*(?:years?|yrs?|ans|années)\s+(?:of\s+)?(?:professional\s+|hands-on\s+|industry\s+)?(?:experience|expérience|d'expérience)",
    re.I,
)


# --------------------------------------------------------------------------------------------
# Education & languages
# --------------------------------------------------------------------------------------------

_DEGREE_PATTERNS: list[tuple[str, str]] = [
    ("phd", r"\b(ph\.?\s?d|doctorate|doctorat|doctor of)\b"),
    ("master", r"\b(master'?s?|msc|m\.sc|mba|meng|m\.eng|ing[ée]nieur d'[ée]tat|dipl[ôo]me d'ing[ée]nieur|engineering degree|bac\s?\+\s?5)\b"),
    ("bachelor", r"\b(bachelor'?s?|bsc|b\.sc|b\.?a\.|beng|licence|license|bac\s?\+\s?3|undergraduate degree)\b"),
    ("associate", r"\b(associate degree|dut|bts|deug|bac\s?\+\s?2|diploma)\b"),
]
_DEGREE_RANK = {"none": 0, "associate": 1, "bachelor": 2, "master": 3, "phd": 4}

_LANGUAGE_NAMES = (
    "english", "french", "arabic", "spanish", "german", "italian", "portuguese", "dutch", "chinese",
    "mandarin", "japanese", "russian", "turkish", "hindi", "urdu", "amazigh", "berber", "tamazight",
    "polish", "romanian", "swedish", "korean", "hebrew", "persian", "farsi", "anglais", "français",
    "francais", "arabe", "espagnol", "allemand", "italien", "portugais",
)
_LANG_CANON = {"anglais": "English", "français": "French", "francais": "French", "arabe": "Arabic",
               "espagnol": "Spanish", "allemand": "German", "italien": "Italian", "portugais": "Portuguese",
               "berber": "Amazigh", "tamazight": "Amazigh", "mandarin": "Chinese", "farsi": "Persian"}
_LEVELS = [
    ("Native", r"native|mother tongue|langue maternelle|maternelle|bilingual|bilingue|c2"),
    ("Fluent", r"fluent|courant|full professional|c1"),
    ("Professional", r"professional|working proficiency|advanced|avancé|b2"),
    ("Intermediate", r"intermediate|intermédiaire|conversational|b1"),
    ("Basic", r"basic|beginner|notions|elementary|débutant|a1|a2"),
]


def _extract_languages(lines: list[str]) -> dict[str, str]:
    """'Français : courant | Anglais : professionnel' or 'French (C1), English' -> {'French': 'Fluent', ...}.

    The level is read from the text between a language name and the next one, so a level is never
    borrowed from a neighbouring language.
    """
    result: dict[str, str] = {}
    text = " ".join(lines)
    matches = list(re.finditer(rf"(?<!\w)({'|'.join(_LANGUAGE_NAMES)})(?!\w)", text, re.I))
    for i, m in enumerate(matches):
        stop = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        detail = text[m.end():stop][:60].lower()
        name = _LANG_CANON.get(m.group(1).lower(), m.group(1).title())
        level = next((lvl for lvl, pat in _LEVELS if re.search(rf"(?<!\w)({pat})(?!\w)", detail)), "")
        if name not in result or (level and not result[name]):
            result[name] = level
    return {k: v or "Professional" for k, v in result.items()}


# --------------------------------------------------------------------------------------------
# Skills & roles
# --------------------------------------------------------------------------------------------

def _skill_pattern(skill: str) -> re.Pattern:
    # Custom boundaries so "c" doesn't match inside "c1", "git" not inside "github",
    # and "c#" / "node.js" / "ci/cd" match as whole tokens. Optional plural "s".
    return re.compile(rf"(?<![\w+#.-]){re.escape(skill)}s?(?![\w+#])", re.I)


# Single-letter / ambiguous skills only count when written exactly like this in the CV.
_CASE_SENSITIVE_SKILLS = {"c": "C", "r": "R", "go": "Go"}

_DISPLAY = {
    "fastapi": "FastAPI", "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB",
    "javascript": "JavaScript", "typescript": "TypeScript", "node.js": "Node.js", "next.js": "Next.js",
    "nest.js": "NestJS", "graphql": "GraphQL", "aws": "AWS", "gcp": "GCP", "sql": "SQL", "css": "CSS",
    "html": "HTML", "ci/cd": "CI/CD", "rest api": "REST API", "restful apis": "RESTful APIs",
    "github": "GitHub", "gitlab": "GitLab", "github actions": "GitHub Actions", "nlp": "NLP",
    "llm": "LLM", "tdd": "TDD", "jwt": "JWT", "oauth2": "OAuth2", "grpc": "gRPC", "php": "PHP",
    "scikit-learn": "scikit-learn", "pytorch": "PyTorch", "tensorflow": "TensorFlow", "numpy": "NumPy",
    "rabbitmq": "RabbitMQ", "bigquery": "BigQuery", "django rest framework": "Django REST Framework",
    "k8s": "K8s", "git": "Git", "ios": "iOS", "dbt": "dbt", "excel": "Excel", "ui/ux": "UI/UX", "etl": "ETL", "pytest": "pytest", "c#": "C#", "c++": "C++",
    ".net": ".NET", "vuejs": "Vue.js", "reactjs": "ReactJS", "sql server": "SQL Server",
    "elasticsearch": "Elasticsearch", "vue": "Vue.js", "tailwind": "Tailwind CSS", "jest": "Jest", "dynamodb": "DynamoDB", "power bi": "Power BI",
}


# Spelling variants counted as one skill (keys are taxonomy entries, values the canonical entry).
SKILL_ALIASES = {
    "css3": "css", "html5": "html", "tailwind css": "tailwind", "vuejs": "vue", "reactjs": "react",
    "postgres": "postgresql", "k8s": "kubernetes", "restful apis": "rest api", "google cloud": "gcp",
    "test-driven development": "tdd", "nest.js": "nest.js",
}


_ACRONYMS = {"ifrs", "gaap", "hse", "qhse", "bim", "kpi", "crm", "erp", "sap", "seo", "sem", "aml", "kyc", "gdpr",
             "rgpd", "hris", "sirh", "pmp", "pmo", "wms", "plc", "hvac", "gpec", "fle", "fmea", "amdec", "vba",
             "b2b", "b2c", "ux", "ui", "ms", "rh", "hr", "iso", "fi", "mm", "pms", "gcp", "s&op", "5s"}
_SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "et", "and", "of", "en", "d'", "à", "for", "the"}
_DOMAIN_DISPLAY = {"autocad": "AutoCAD", "hubspot": "HubSpot", "solidworks": "SolidWorks", "quickbooks": "QuickBooks",
                   "mailchimp": "Mailchimp", "wordpress": "WordPress", "powerpoint": "PowerPoint", "linkedin": "LinkedIn",
                   "e-commerce": "E-commerce", "matlab": "MATLAB", "catia": "CATIA", "tax": "Tax", "lean": "Lean"}


def display_skill(skill: str) -> str:
    if skill in _DISPLAY:
        return _DISPLAY[skill]
    if skill in _CASE_SENSITIVE_SKILLS:
        return _CASE_SENSITIVE_SKILLS[skill]
    if skill in _DOMAIN_DISPLAY:
        return _DOMAIN_DISPLAY[skill]
    words = skill.split()
    if len(words) == 1:
        return skill.upper() if skill in _ACRONYMS or len(skill) <= 3 else skill.title()
    out = []
    for i, w in enumerate(words):
        if w in _ACRONYMS:
            out.append(w.upper())
        elif i and w in _SMALL_WORDS:
            out.append(w)
        else:
            out.append(_DOMAIN_DISPLAY.get(w, w[:1].upper() + w[1:]))
    return " ".join(out)


# Weighted skill prototypes, one per role (the class centroids of the classifier).
ROLE_PROTOTYPES: dict[str, dict[str, float]] = {
    "Backend Engineer": {"python": 1, "java": 1, "go": .8, "golang": .8, "node.js": .8, "c#": .7, "django": .8,
                         "fastapi": .9, "flask": .7, "spring boot": .9, "postgresql": .8, "mysql": .6,
                         "redis": .7, "rest api": 1, "microservices": .9, "docker": .6, "rabbitmq": .6,
                         "kafka": .6, "sql": .6, "graphql": .5, "celery": .5},
    "Python Developer": {"python": 1.5, "django": 1, "fastapi": 1, "flask": 1, "celery": .6, "pandas": .5,
                         "pytest": .6, "django rest framework": .8, "sql": .4},
    "Java Developer": {"java": 1.5, "spring boot": 1, "spring mvc": .7, "hibernate": .8, "jpa": .7,
                       "maven": .5, "junit": .6, "microservices": .4},
    "Frontend Developer": {"javascript": 1, "typescript": 1, "react": 1, "angular": .9, "vue": .9,
                           "next.js": .8, "html": .8, "css": .8, "tailwind": .5, "redux": .5},
    # Needs both sides: front-end skills alone should not look full stack.
    "Full Stack Developer": {"javascript": .7, "typescript": .7, "react": .7, "node.js": 1, "express": .8,
                             "python": .6, "java": .5, "rest api": .8, "postgresql": .7, "mongodb": .7,
                             "sql": .5, "docker": .4, "html": .3, "css": .3},
    "DevOps Engineer": {"docker": 1, "kubernetes": 1, "terraform": 1, "ansible": .8, "ci/cd": 1, "jenkins": .7,
                        "github actions": .7, "aws": .8, "gcp": .7, "azure": .7, "linux": .7, "bash": .6,
                        "prometheus": .6, "grafana": .5, "helm": .6},
    "Cloud Engineer": {"aws": 1, "gcp": 1, "azure": 1, "terraform": .9, "kubernetes": .7, "docker": .5,
                       "cloud computing": .8, "serverless": .6},
    "Data Engineer": {"python": .7, "sql": 1, "airflow": 1, "spark": 1, "etl": 1, "bigquery": .8, "pandas": .6,
                      "kafka": .7, "dbt": .8, "snowflake": .8, "postgresql": .5, "data pipelines": .8},
    "Data Scientist": {"python": .7, "pandas": .8, "numpy": .7, "scikit-learn": 1, "machine learning": 1,
                       "statistics": .8, "data science": 1, "data analysis": .7, "tensorflow": .6, "pytorch": .6},
    "Machine Learning Engineer": {"python": .6, "machine learning": 1, "deep learning": 1, "pytorch": 1,
                                  "tensorflow": .9, "scikit-learn": .7, "nlp": .7, "llm": .8, "mlops": .8,
                                  "computer vision": .7, "generative ai": .7},
    "Data Analyst": {"sql": 1, "excel": .9, "power bi": 1, "tableau": 1, "data analysis": 1, "python": .4,
                     "pandas": .5, "statistics": .6},
    "Mobile Developer": {"kotlin": 1, "swift": 1, "android": 1, "ios": 1, "flutter": 1, "react native": 1,
                         "dart": .8},
    "QA / Test Automation Engineer": {"selenium": 1, "cypress": 1, "playwright": .9, "pytest": .6, "junit": .6,
                                      "test automation": 1, "unit testing": .6, "tdd": .5},
}

# Shown first if found in the text: specialisations that are more specific than the prototypes.
_ROLE_NORMALIZE = [
    (r"back[\s-]?end", "Backend Engineer"), (r"front[\s-]?end", "Frontend Developer"),
    (r"full[\s-]?stack", "Full Stack Developer"), (r"devops|site reliability|\bsre\b", "DevOps Engineer"),
    (r"data engineer", "Data Engineer"), (r"data scien", "Data Scientist"),
    (r"machine learning|ml engineer|ai engineer", "Machine Learning Engineer"),
    (r"data analyst", "Data Analyst"), (r"python developer|python engineer", "Python Developer"),
    (r"java developer|java engineer", "Java Developer"), (r"mobile|android|ios developer", "Mobile Developer"),
    (r"cloud engineer|cloud architect", "Cloud Engineer"), (r"\bqa\b|test automation|quality assurance", "QA / Test Automation Engineer"),
    (r"software engineer|software developer|ingénieur logiciel|développeur", "Software Engineer"),
]


def _normalize_role(text: str) -> str | None:
    low = text.lower()
    for pat, role in _ROLE_NORMALIZE:
        if re.search(pat, low):
            return role
    return None


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def predict_roles(skill_weights: dict[str, float], top_k: int = 4, min_score: float = 0.25) -> list[tuple[str, float]]:
    """Nearest-centroid role classification by cosine similarity of skill vectors."""
    scores = [(role, _cosine(skill_weights, proto)) for role, proto in ROLE_PROTOTYPES.items()]
    scores = [(r, round(s, 3)) for r, s in scores if s >= min_score]
    return sorted(scores, key=lambda x: x[1], reverse=True)[:top_k]


def _stated_target_roles(text: str) -> list[str]:
    roles: list[str] = []
    for m in re.finditer(r"(?:looking for|seeking|targeting|interested in|à la recherche d|recherche un)[^.\n]{0,160}", text, re.I):
        chunk = m.group(0)
        for piece in re.split(r",|\bor\b|\band\b|/|\bou\b|\bet\b", chunk):
            role = _normalize_role(piece)
            if not role:
                # "...d'un poste de Responsable Marketing" -> "Responsable Marketing"
                tail = re.sub(r"^.*?\b(?:poste|position|role|job|opportunit\w*)\s+(?:de|d'|as|of|en tant que)?\s*|"
                              r"^(?:looking for|seeking|targeting|interested in|à la recherche d'?|recherche)\s+(?:an?|un|une)?\s*",
                              "", piece.strip(), flags=re.I)
                role = _clean_title(tail)
            if role and role not in roles:
                roles.append(role)
    return roles


def _clean_title(text: str) -> str:
    """'Senior Marketing Manager (CDI)' -> 'Senior Marketing Manager'; '' if it doesn't look like a title."""
    t = re.sub(r"\(.*?\)|\b(?:cdi|cdd|stage|internship|full[- ]time|part[- ]time|freelance)\b", " ", text, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,;:-–—|")
    if not t or len(t) > 60 or len(t.split()) > 7 or any(ch.isdigit() for ch in t):
        return ""
    low = t.lower()
    return t if any(re.search(rf"\b{re.escape(w)}\b", low) for w in _ROLE_WORDS) else ""


_LABEL_PREFIX = re.compile(r"^\s*[\w &'’/-]{2,30}\s*:\s*")


def _listed_skills(lines: list[str]) -> list[str]:
    """Items of a Skills section: 'Tools: Excel, SAP • Negotiation' -> ['Excel', 'SAP', 'Negotiation']."""
    items: list[str] = []
    for line in lines:
        line = re.sub(r"\([^)]*\)?", " ", _LABEL_PREFIX.sub("", line))
        for raw in re.split(r"\s*(?:[,;•|·▪●◦]|\s-\s|\s–\s)\s*", line):
            item = raw.strip(" .:-–*()")
            words = item.split()
            if not (2 <= len(item) <= 40 and 1 <= len(words) <= 4):
                continue
            if re.search(r"\d{3,}|@|https?://", item) or re.fullmatch(r"[\W\d]+", item):
                continue
            if item.lower() in {"and", "et", "or", "ou", "etc", "skills", "tools", "languages", "compétences"}:
                continue
            items.append(item[0].upper() + item[1:] if item.islower() else item)
    return items[:30]


# --------------------------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------------------------

def parse_cv(text: str, taxonomy: dict[str, list[str]], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    header, sections = split_sections(text)
    full = text

    # --- identity & contact
    name = next((line for line in header[:4] if _looks_like_name(line)), "")
    email_m = _EMAIL_RE.search(full)
    phone_m = _PHONE_RE.search("\n".join(header) or full)
    linkedin_m = _LINKEDIN_RE.search(full)
    github_m = _GITHUB_RE.search(full)
    title = _extract_title(header, name)
    location = _extract_location(header)

    # --- experience
    exp_lines = sections.get("experience") or []
    entries = _experience_entries(exp_lines, today)
    computed_years = _total_experience_years(entries) if entries else 0.0
    claimed = [int(x) for x in _CLAIMED_YEARS_RE.findall(full) if 0 < int(x) < 50]
    # The candidate's own stated figure wins (it is what recruiters read); otherwise use the dates.
    experience_years = max(claimed) if claimed else int(computed_years)

    # --- education (search the education section first so job titles like "Engineer" don't count)
    edu_lines = sections.get("education") or []
    edu_text = "\n".join(edu_lines) or full
    degree_level = "none"
    for level, pat in _DEGREE_PATTERNS:
        if re.search(pat, edu_text, re.I) and _DEGREE_RANK[level] > _DEGREE_RANK[degree_level]:
            degree_level = level
    education = [line for line in edu_lines if re.search(r"\d{4}|degree|master|bachelor|licence|diplôme|university|université|school|école", line, re.I)][:5]

    # --- skills: sublinear TF, boosted when the skill appears in experience (actually used)
    used_text = "\n".join(exp_lines + sections.get("projects", []))
    categorized: dict[str, list[str]] = {}
    weights: dict[str, float] = {}
    domain_weight: dict[str, float] = {}
    category_domain = {c: "tech" for c in taxonomy} | {c: c for c in DOMAIN_TAXONOMY}
    for category, skills in {**taxonomy, **DOMAIN_TAXONOMY}.items():
        for skill in skills:
            if skill in _CASE_SENSITIVE_SKILLS:
                hits = len(re.findall(rf"(?<![\w+#./-]){re.escape(_CASE_SENSITIVE_SKILLS[skill])}(?![\w+#])", full))
                used = len(re.findall(rf"(?<![\w+#./-]){re.escape(_CASE_SENSITIVE_SKILLS[skill])}(?![\w+#])", used_text))
            else:
                pat = _skill_pattern(skill)
                hits = len(pat.findall(full))
                used = len(pat.findall(used_text))
            if not hits:
                continue
            w = 1.0 + math.log(hits) + (0.5 if used else 0.0)
            skill = SKILL_ALIASES.get(skill, skill)
            weights[skill] = max(weights.get(skill, 0.0), round(w, 3))
            dom = category_domain[category]
            domain_weight[dom] = domain_weight.get(dom, 0.0) + w
            disp = display_skill(skill)
            if disp not in categorized.setdefault(category, []):
                categorized[category].append(disp)
    categorized = {k: v for k, v in categorized.items() if v}

    # Skills the candidate lists themselves (any profession), even if no taxonomy knows them.
    known = {display_skill(k).lower() for k in weights}
    listed: list[str] = []
    for item in _listed_skills(sections.get("skills", [])):
        key = item.lower()
        if key in known or key in (s.lower() for s in listed):
            continue
        listed.append(item)
        weights[key] = max(weights.get(key, 0.0), 1.5)
        _DISPLAY.setdefault(key, item)
    if listed:
        categorized.setdefault("listed", []).extend(listed)

    # The profession: the domain carrying the most skill weight (generic office/PM skills only as a last resort)
    core = {d: w for d, w in domain_weight.items() if d not in SUPPORTING_DOMAINS}
    domain = max(core or domain_weight, key=(core or domain_weight).get) if domain_weight else ""

    ranked = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))
    top_skills = [display_skill(k) for k, _ in ranked[:20]]

    # --- roles
    stated = _stated_target_roles(full)
    held = []
    for candidate in [title] + [e["role"] for e in entries]:
        role = _normalize_role(candidate or "")
        if role and role not in held:
            held.append(role)
    # Titles we can't map to a known software role are kept as the candidate wrote them.
    for candidate in [title] + [e["role"] for e in entries]:
        cleaned = _clean_title(candidate or "")
        if cleaned and not _normalize_role(cleaned) and cleaned.lower() not in (h.lower() for h in held):
            held.append(cleaned)
    # An experienced candidate doesn't target the junior / intern roles they started in.
    if experience_years >= 3:
        held = [h for h in held if not re.search(r"\b(junior|jr\.?|intern|trainee|stagiaire|apprenti|débutant)\b", h, re.I)]
    predicted = predict_roles(weights) if domain in ("tech", "") else []
    target_roles: list[str] = []
    for role in stated + held + [r for r, _ in predicted]:
        if role not in target_roles:
            target_roles.append(role)
    target_roles = target_roles[:6]

    # --- seniority
    title_low = (title or "").lower()
    if re.search(r"\b(senior|sr\.?|lead|principal|staff|head of|architect)\b", title_low) or experience_years >= 6:
        seniority = "senior"
    elif re.search(r"\b(junior|jr\.?|graduate|intern|trainee|stagiaire|débutant)\b", title_low) or experience_years < 3:
        seniority = "entry"
    else:
        seniority = "mid"

    # --- location preferences
    prefs_text = " ".join(header + sections.get("summary", [])).lower()
    target_locations: list[str] = []
    if re.search(r"\bremote\b|télétravail|full[- ]remote", prefs_text):
        target_locations.append("Remote")
    if re.search(r"\b(eu|europe|european union)\b", prefs_text):
        target_locations.append("Europe")
    if location:
        country = location.split(",")[-1].strip()
        if country and country not in target_locations:
            target_locations.append(country)

    # --- summary: the candidate's own words, else a neutral generated line
    summary = " ".join(sections.get("summary", []))[:600].strip()
    if not summary:
        role_label = title or (target_roles[0] if target_roles else "Professional")
        skills_label = ", ".join(top_skills[:5])
        summary = f"{role_label} with {experience_years} years of experience" + (f" in {skills_label}." if skills_label else ".")

    return {
        "name": name,
        "headline": title,
        "email": email_m.group(0) if email_m else "",
        "phone": re.sub(r"\s+", " ", phone_m.group(0)).strip() if phone_m else "",
        "location": location,
        "linkedin": f"https://{linkedin_m.group(0)}" if linkedin_m else "",
        "github": f"https://{github_m.group(0)}" if github_m else "",
        "education": education,
        "degree_level": degree_level,
        "experience": [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries],
        "experience_years": experience_years,
        "experience_years_from_dates": round(computed_years, 1),
        "seniority": seniority,
        "categorized_skills": categorized,
        "top_skills": top_skills,
        "skill_weights": weights,
        "target_roles": target_roles,
        "role_scores": dict(predicted),
        "languages": _extract_languages(sections.get("languages", [])),
        "target_locations": target_locations,
        "summary": summary,
        "domain": domain,
        "domain_label": DOMAIN_LABELS.get(domain, ""),
    }
