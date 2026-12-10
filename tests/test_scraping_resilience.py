"""A slow or blocked site must not erase the jobs other sites found, and Indeed must get a real country."""
import logging

import pandas as pd
import pytest

from src.ingestion import scraper


def _fake_scrape(slow_sites=()):
    def run(kwargs, timeout_seconds=45.0):
        site = kwargs["site_name"][0]
        if site in slow_sites:
            raise TimeoutError(f"JobSpy scrape exceeded hard deadline of {timeout_seconds}s")
        return pd.DataFrame([{"site": site, "title": f"job from {site}"}])
    return run


@pytest.fixture(autouse=True)
def _reset_linkedin_pause(monkeypatch):
    monkeypatch.setattr(scraper, "_linkedin_blocked_until", 0.0)
    monkeypatch.setattr(scraper, "scrape_jobs", object())  # "installed"


def test_slow_linkedin_keeps_indeed_jobs(monkeypatch):
    monkeypatch.setattr(scraper, "_run_scrape_with_timeout", _fake_scrape(slow_sites=("linkedin",)))
    df, had_error, _, _ = scraper._scrape_one_query(
        {"term": "Chargé de recrutement", "location": "Marseille", "country": "France", "sites": ["linkedin", "indeed"]})
    assert not had_error
    assert list(df["site"]) == ["indeed"]


def test_linkedin_429_pauses_linkedin(monkeypatch):
    calls = []
    def run(kwargs, timeout_seconds=45.0):
        calls.append(kwargs["site_name"][0])
        return pd.DataFrame([{"site": kwargs["site_name"][0]}])
    monkeypatch.setattr(scraper, "_run_scrape_with_timeout", run)
    logging.getLogger("JobSpy:LinkedIn").error("LinkedIn: Max retries exceeded (Caused by ResponseError('too many 429 error responses'))")
    assert scraper.linkedin_paused()
    df, had_error, _, _ = scraper._scrape_one_query(
        {"term": "Recruteur", "location": "Paris", "country": "France", "sites": ["linkedin", "indeed"]})
    assert calls == ["indeed"] and not had_error and len(df.index) == 1


def test_only_linkedin_paused_is_not_an_error(monkeypatch):
    monkeypatch.setattr(scraper, "_run_scrape_with_timeout", _fake_scrape())
    monkeypatch.setattr(scraper, "_linkedin_blocked_until", 10**12)
    df, had_error, _, _ = scraper._scrape_one_query({"term": "x", "location": "", "is_remote": True, "sites": ["linkedin"]})
    assert df.empty and not had_error


@pytest.mark.parametrize("place,country", [
    ("Ile de France", "france"), ("Marseille", "france"), ("Nice", "france"),  # Nice: from the person's own location
    ("Casablanca", "morocco"), ("Morocco", "morocco"), ("Bruxelles", "belgium"),
])
def test_indeed_searches_the_country_the_city_is_in(place, country):
    from src.candidate.profile_manager import generate_search_matrix
    q = generate_search_matrix({"target_titles": ["Chargé de recrutement"], "target_locations": [place],
                                "current_location": "Paris, France"})[0]
    assert scraper._jobspy_country(q, ["indeed"]) == country


def test_unknown_country_skips_indeed_instead_of_searching_the_wrong_one(monkeypatch):
    seen = []
    monkeypatch.setattr(scraper, "_run_scrape_with_timeout", lambda kw, timeout_seconds=45.0: seen.append(kw) or pd.DataFrame())
    scraper._scrape_one_query({"term": "x", "location": "Atlantis", "country": None, "sites": ["linkedin", "indeed"]})
    assert [kw["site_name"] for kw in seen] == [["linkedin"]]
