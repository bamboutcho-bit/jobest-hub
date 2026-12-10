"""The French interface: dictionary is valid and both pages load the translator and the language switch."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "dashboard" / "static"
TEMPLATES = ROOT / "src" / "dashboard" / "templates"


def test_french_dictionary_is_valid():
    data = json.loads((STATIC / "i18n" / "fr.json").read_text(encoding="utf-8"))
    strings = data["strings"]
    assert len(strings) > 1500
    assert all(isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in strings.items())
    for key in ("Sign in", "Create my account", "Where you want to work", "Send the application automatically"):
        assert key in strings
    for p in data["patterns"]:
        re.compile(p["re"])  # every pattern must be a valid regular expression


def test_pages_load_translator_and_switch():
    for page in ("dashboard.html", "landing.html"):
        html = (TEMPLATES / page).read_text(encoding="utf-8")
        assert "/static/js/i18n.js" in html
        assert "data-lang-switch" in html


def test_city_picker_data():
    js = (STATIC / "js" / "locations.js").read_text(encoding="utf-8")
    assert "JOBESTHUB_CITIES" in js and "'Casablanca'" in js and "'Paris'" in js
