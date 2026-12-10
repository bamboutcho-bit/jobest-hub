"""Automatic applications follow the person's current countries/cities ("Where you want to work")."""
import pytest

from src.application import auto_apply
from src.evaluation.location_gate import job_in_chosen_places


def _p(*places):
    return {"target_locations": list(places)}


@pytest.mark.parametrize("job,places,expected", [
    ({"location": "Lyon, Auvergne-Rhône-Alpes, France"}, ("Lyon, France",), True),
    ({"location": "Villeurbanne, France", "search_location": "Lyon, France"}, ("Lyon, France",), True),
    ({"location": "Paris, Île-de-France, France"}, ("Lyon, France",), False),
    ({"location": "Paris, Île-de-France, France"}, ("France",), True),
    ({"location": "Casablanca, Casablanca-Settat, Morocco"}, ("France",), False),
    ({"location": "Casablanca"}, ("Morocco",), True),
    ({"location": "Kuwait City, Kuwait"}, ("Kuwait",), True),
    ({"location": "Anywhere", "is_remote": True}, ("France",), False),
    ({"location": "Anywhere", "is_remote": True}, ("France", "Remote"), True),
    ({"location": "Berlin, Germany"}, ("Europe",), True),
    ({"location": "Montréal, QC"}, ("Montreal, Canada",), True),
    ({"location": "Dubai"}, ("United Arab Emirates",), True),
    ({"location": "Unknown", "search_location": "France"}, ("France",), True),
    ({"location": "Unknown"}, ("France",), False),
    ({"location": "Rabat"}, (), True),
])
def test_job_in_chosen_places(job, places, expected):
    assert job_in_chosen_places(job, _p(*places))[0] is expected


def test_changing_places_changes_what_is_applied_to():
    job = {"location": "Marseille, Provence-Alpes-Côte d'Azur, France"}
    assert job_in_chosen_places(job, _p("Marseille, France"))[0]
    # The person switches to Morocco only: the same job is no longer applied to automatically
    assert not job_in_chosen_places(job, _p("Casablanca, Morocco", "Rabat, Morocco"))[0]


def test_automatic_apply_is_held_outside_chosen_places(monkeypatch):
    sent = []
    monkeypatch.setattr(auto_apply, "_send_email", lambda *a, **k: sent.append(1) or (True, None))
    job = {"id": None, "user_id": None, "title": "Accountant", "company": "Acme",
           "location": "Paris, France", "is_remote": False, "search_location": "Paris, France",
           "raw_description": "Send your CV to jobs@acme-example.com", "application_emails": "jobs@acme-example.com"}
    res = auto_apply.apply_to_job(job, session=None, profile=_p("Casablanca, Morocco"))
    assert res["application_status"] == "held_location"
    assert res["applied"] is False
    assert "Casablanca, Morocco" in res["application_error"]
    assert not sent


def test_manual_apply_is_not_restricted_by_places(monkeypatch):
    job = {"id": None, "user_id": None, "title": "Accountant", "company": "Acme",
           "location": "Paris, France", "is_remote": False,
           "raw_description": "", "application_emails": None}
    res = auto_apply.apply_to_job(job, session=None, profile=_p("Casablanca, Morocco"), manual=True)
    assert res.get("application_status") != "held_location"
