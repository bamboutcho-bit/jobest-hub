"""Does a job sit in one of the places the person chose to work ("Where you want to work")?

Automatic applications are only sent to jobs that do. The check always uses the person's current choices,
so after they change their countries or cities, jobs found earlier for other places are no longer applied to
automatically (they stay in the list, and the person can still apply by hand).

Rules, per chosen place:
- "Remote" (or anywhere/worldwide): remote jobs.
- A region ("Europe", "MENA", "North America"...): jobs located in that region.
- A country ("France"): jobs located in that country.
- A city ("Lyon, France" or "Lyon"): jobs whose location names that city, or that were found by searching
  that city (job sites include the surrounding area, e.g. Villeurbanne for Lyon).
No places chosen means no restriction.
"""
from __future__ import annotations

import re
import unicodedata

from src.evaluation.match_rules import place_tags

# Every country name a person can pick (same list as the dashboard), plus common short forms.
COUNTRY_NAMES = frozenset({
    'Afghanistan', 'Albania', 'Algeria', 'Andorra', 'Angola', 'Antigua and Barbuda', 'Argentina', 'Armenia',
    'Australia', 'Austria', 'Azerbaijan', 'Bahamas', 'Bahrain', 'Bangladesh', 'Barbados', 'Belarus',
    'Belgium', 'Belize', 'Benin', 'Bhutan', 'Bolivia', 'Bosnia and Herzegovina', 'Botswana', 'Brazil',
    'Brunei', 'Bulgaria', 'Burkina Faso', 'Burundi', 'Cabo Verde', 'Cambodia', 'Cameroon', 'Canada',
    'Central African Republic', 'Chad', 'Chile', 'China', 'Colombia', 'Comoros', 'Congo', 'Costa Rica',
    'Croatia', 'Cuba', 'Cyprus', 'Czech Republic', 'Czechia', "Côte d'Ivoire", 'Denmark', 'Djibouti',
    'Dominica', 'Dominican Republic', 'Ecuador', 'Egypt', 'El Salvador', 'Equatorial Guinea', 'Eritrea',
    'Estonia', 'Eswatini', 'Ethiopia', 'Fiji', 'Finland', 'France', 'Gabon', 'Gambia', 'Georgia', 'Germany',
    'Ghana', 'Greece', 'Grenada', 'Guatemala', 'Guinea', 'Guinea-Bissau', 'Guyana', 'Haiti', 'Holland',
    'Honduras', 'Hungary', 'Iceland', 'India', 'Indonesia', 'Iran', 'Iraq', 'Ireland', 'Israel', 'Italy',
    'Ivory Coast', 'Jamaica', 'Japan', 'Jordan', 'Kazakhstan', 'Kenya', 'Kiribati', 'Kuwait', 'Kyrgyzstan',
    'Laos', 'Latvia', 'Lebanon', 'Lesotho', 'Liberia', 'Libya', 'Liechtenstein', 'Lithuania', 'Luxembourg',
    'Madagascar', 'Malawi', 'Malaysia', 'Maldives', 'Mali', 'Malta', 'Maroc', 'Marshall Islands',
    'Mauritania', 'Mauritius', 'Mexico', 'Micronesia', 'Moldova', 'Monaco', 'Mongolia', 'Montenegro',
    'Morocco', 'Mozambique', 'Myanmar', 'Namibia', 'Nauru', 'Nepal', 'Netherlands', 'New Zealand',
    'Nicaragua', 'Niger', 'Nigeria', 'North Korea', 'North Macedonia', 'Norway', 'Oman', 'Pakistan', 'Palau',
    'Palestine', 'Panama', 'Papua New Guinea', 'Paraguay', 'Peru', 'Philippines', 'Poland', 'Portugal',
    'Qatar', 'Romania', 'Russia', 'Rwanda', 'Saint Kitts and Nevis', 'Saint Lucia',
    'Saint Vincent and the Grenadines', 'Samoa', 'San Marino', 'Sao Tome and Principe', 'Saudi Arabia',
    'Senegal', 'Serbia', 'Seychelles', 'Sierra Leone', 'Singapore', 'Slovakia', 'Slovenia', 'Solomon Islands',
    'Somalia', 'South Africa', 'South Korea', 'South Sudan', 'Spain', 'Sri Lanka', 'Sudan', 'Suriname',
    'Sweden', 'Switzerland', 'Syria', 'Taiwan', 'Tajikistan', 'Tanzania', 'Thailand', 'Timor-Leste', 'Togo',
    'Tonga', 'Trinidad and Tobago', 'Tunisia', 'Turkey', 'Turkmenistan', 'Tuvalu', 'UAE', 'UK', 'USA',
    'Uganda', 'Ukraine', 'United Arab Emirates', 'United Kingdom', 'United States', 'Uruguay', 'Uzbekistan',
    'Vanuatu', 'Vatican City', 'Venezuela', 'Vietnam', 'Yemen', 'Zambia', 'Zimbabwe',
})

_REMOTE_WORDS = {"remote", "anywhere", "worldwide", "télétravail", "teletravail", "global remote"}
_REGIONS = {"europe", "eu", "emea", "mena", "middle east", "africa", "north america", "americas",
            "latam", "latin america", "asia", "apac"}


def _plain(text: str) -> str:
    """Lowercase, no accents, single spaces: "Montréal,  QC" -> "montreal, qc"."""
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(t.lower().split())


def _countries(place: str) -> set[str]:
    """Country tags of a place: {'france'} for "Lyon, France" or "Paris"."""
    return {t for t in place_tags(place) if t not in _REGIONS}


_COUNTRY_PLAIN = None


def _is_country(place: str) -> bool:
    """True for a plain country name ("France", "United Arab Emirates"), not for a city in it."""
    global _COUNTRY_PLAIN
    if _COUNTRY_PLAIN is None:
        _COUNTRY_PLAIN = {_plain(n) for n in COUNTRY_NAMES}
    return _plain(place) in _COUNTRY_PLAIN


def _names_place(loc_plain: str, name_plain: str) -> bool:
    return bool(re.search(rf"(?<![a-z]){re.escape(name_plain)}(?![a-z])", loc_plain))


def place_matches(target: str, *, location: str, is_remote: bool, search_location: str = "") -> bool:
    t = _plain(target)
    loc = _plain(location)
    if not t:
        return False
    if t in _REMOTE_WORDS:
        return bool(is_remote) or "remote" in loc or "teletravail" in loc
    if t in _REGIONS:
        return t in place_tags(location) or bool(search_location and _plain(search_location) == t)
    if "," not in target and _is_country(target):
        wanted = _countries(target)
        if wanted and (wanted & _countries(location) or (search_location and wanted & _countries(search_location))):
            return True
        return _names_place(loc, t) or bool(search_location and _names_place(_plain(search_location), t))
    # A city, possibly written "City, Country"
    city = _plain(target.split(",")[0])
    if city and _names_place(loc, city):
        return True
    if search_location and _plain(search_location) == t:
        return True
    return False


def job_in_chosen_places(job: dict, profile: dict | None) -> tuple[bool, str]:
    """(allowed, reason). `job` needs location, is_remote and, if known, search_location."""
    targets = [str(x).strip() for x in ((profile or {}).get("target_locations") or []) if str(x).strip()]
    if not targets:
        return True, "no places chosen"
    location = str(job.get("location") or "")
    is_remote = bool(job.get("is_remote"))
    search_location = str(job.get("search_location") or "")
    for target in targets:
        if place_matches(target, location=location, is_remote=is_remote, search_location=search_location):
            return True, f"matches {target}"
    where = location or "unknown location"
    return False, f"{where} is not in your chosen places ({', '.join(targets)})"
