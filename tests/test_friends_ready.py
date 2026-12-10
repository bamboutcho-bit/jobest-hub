"""Several people sharing one installation: separate settings, a complete profile before any
automation, safe sending limits, and CVs/letters that work for any profession."""
import secrets

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from src.auth.service import create_session_token
from src.candidate import letter_text
from src.candidate.cv_ml_engine import analyze_cv_content
from src.candidate.readiness import user_readiness, users_ready_for_automation
from src.dashboard.app import app
from src.storage.db import get_session
from src.storage.models import CandidateProfile, User, UserRole, UserSetting
from src.storage.user_settings import clamp_apply_mode, get_user_effective_settings

LONG_CV = "Experience\n" + "Did useful work for clients and colleagues. " * 10


def _new_user() -> tuple[int, TestClient]:
    email = f"friend-{secrets.token_hex(4)}@example.com"
    with get_session() as s:
        u = User(email=email, password_hash="x", full_name="", role=UserRole.USER.value, is_active=True)
        s.add(u)
        s.commit()
        uid = u.id
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {create_session_token(uid, email, UserRole.USER.value)}"
    return uid, c


def _complete_profile(client: TestClient, **over):
    body = {
        "name": "Salma Bennani", "headline": "Marketing Manager", "current_location": "Casablanca, Morocco",
        "target_titles": ["Marketing Manager"], "core_stack": ["SEO", "Google Ads", "Content Marketing"],
        "target_locations": ["Morocco", "Remote"], "experience_years": 6, "resume_text": LONG_CV,
    }
    body.update(over)
    r = client.post("/api/user/quick_onboard", json=body)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- separation & readiness

def test_new_user_gets_an_empty_profile_not_the_builtin_example():
    uid, client = _new_user()
    st = client.get("/api/user/setup_status").json()
    assert st["profile"]["target_titles"] == [] and st["profile"]["core_stack"] == []
    assert st["is_complete"] is False and "Upload your CV" in st["missing"]


def test_search_refused_until_profile_complete_then_allowed(monkeypatch):
    uid, client = _new_user()
    r = client.post("/api/pipeline/run")
    assert r.status_code == 400 and "Complete your profile" in r.json()["detail"]

    _complete_profile(client)
    assert user_readiness(uid)["ready"] is True
    started = []
    monkeypatch.setattr("src.dashboard.app._start_user_pipeline", lambda user_id, name="x": started.append(user_id) or True)
    assert client.post("/api/pipeline/run").status_code == 200
    assert started == [uid]


def test_automation_switch_needs_complete_profile_and_scheduler_respects_it():
    uid, client = _new_user()
    r = client.post("/api/user/automation", json={"enabled": True})
    assert r.status_code == 400
    _complete_profile(client)
    assert uid not in users_ready_for_automation()          # ready, but not switched on
    assert client.post("/api/user/automation", json={"enabled": True}).status_code == 200
    assert uid in users_ready_for_automation()
    client.post("/api/user/automation", json={"enabled": False})
    assert uid not in users_ready_for_automation()


def test_scheduler_never_creates_a_profile_for_someone():
    uid, _ = _new_user()
    from scripts.run_pipeline import run_full_cycle  # noqa: F401  (import must not have side effects)
    assert uid not in users_ready_for_automation()
    with get_session() as s:
        assert s.query(CandidateProfile).filter(CandidateProfile.user_id == uid).count() == 0


def test_one_users_settings_never_leak_to_another():
    a, ca = _new_user()
    b, cb = _new_user()
    _complete_profile(ca, sender_email="a@example.com", smtp_password="secret-a")
    st_b = cb.get("/api/user/setup_status").json()
    assert st_b["settings"]["sender_email"] == "" and st_b["settings"]["has_smtp_password"] is False
    assert st_b["profile"]["name"] != "Salma Bennani"


# ---------------------------------------------------------------- sending limits

@pytest.mark.parametrize("user,server,expected", [
    ("send", "draft", "draft"), ("send", "send", "send"), ("draft", "send", "draft"),
    ("off", "send", "off"), ("live", "send", "draft"), (None, "send", "send"),
])
def test_user_mode_can_never_exceed_the_server(user, server, expected):
    assert clamp_apply_mode(user, server) == expected


def test_user_custom_env_cannot_switch_sending_on(monkeypatch):
    monkeypatch.setattr(settings, "auto_apply_mode", "draft")
    monkeypatch.setattr(settings, "outbound_send_enabled", False)
    uid, client = _new_user()
    with get_session() as s:
        s.add(UserSetting(user_id=uid, auto_apply_mode="send",
                          custom_env_json='{"OUTBOUND_SEND_ENABLED": true, "AUTO_APPLY_MODE": "send"}'))
        s.commit()
    eff = get_user_effective_settings(uid)
    assert eff["auto_apply_mode"] == "draft"
    assert eff["outbound_send_enabled"] is False


def test_new_user_settings_default_to_draft():
    uid, client = _new_user()
    _complete_profile(client)
    with get_session() as s:
        assert s.query(UserSetting).filter_by(user_id=uid).one().auto_apply_mode == "draft"


# ---------------------------------------------------------------- any profession

ACCOUNTANT = """Omar Haddad
Senior Accountant
Rabat, Morocco | omar.haddad@example.com

WORK EXPERIENCE
Senior Accountant, Deloitte Morocco    Sep 2019 - Present
Month-end close, consolidation under IFRS, accounts payable and bank reconciliation
Junior Accountant, Attijariwafa Bank    Jul 2017 - Aug 2019
Payroll, tax declarations, budgeting and forecasting

SKILLS
Accounting: IFRS, Consolidation, Tax, Payroll
Tools: SAP FI, Sage, Excel (advanced), Power BI

LANGUAGES
English: fluent; French: fluent; Arabic: native
"""

MARKETER_FR = """Salma Bennani
Responsable Marketing Digital | Casablanca, Maroc

PROFIL
À la recherche d'un poste de Responsable Marketing ou Growth Manager.

EXPÉRIENCES PROFESSIONNELLES
Responsable Marketing Digital — Marjane Group    Janvier 2021 - Présent
Campagnes Google Ads et Meta Ads, stratégie SEO et content marketing

COMPÉTENCES
Marketing digital, SEO, Google Ads, Google Analytics, HubSpot, Copywriting

LANGUES
Français : courant | Anglais : professionnel | Arabe : langue maternelle
"""


def test_accountant_cv_gives_accounting_profile():
    r = analyze_cv_content(ACCOUNTANT)
    assert r["domain"] == "finance_accounting"
    assert r["target_roles"] == ["Senior Accountant"]  # the junior role they started in isn't a target
    assert {"IFRS", "Consolidation", "Payroll"} <= set(r["top_skills"])
    assert not any("(" in s for s in r["top_skills"])
    assert r["languages"] == {"English": "Fluent", "French": "Fluent", "Arabic": "Native"}


def test_french_marketing_cv_keeps_stated_and_held_titles():
    r = analyze_cv_content(MARKETER_FR)
    assert r["domain"] == "marketing"
    assert r["target_roles"][:2] == ["Responsable Marketing", "Growth Manager"]
    assert "SEO" in r["top_skills"] and "Google Ads" in r["top_skills"]
    assert r["languages"] == {"French": "Fluent", "English": "Professional", "Arabic": "Native"}


def test_application_text_has_no_software_wording_for_other_professions():
    profile = {"name": "Omar Haddad", "headline": "Senior Accountant", "experience_years": 7,
               "core_stack": ["IFRS", "Consolidation", "Tax"], "current_location": "Rabat, Morocco"}
    texts = [
        letter_text.application_email("Acme", "Chief Accountant", "Omar Haddad", profile),
        letter_text.application_email("Acme", "Chef Comptable", "Omar Haddad", profile, french=True),
        letter_text.pitch("Acme", "Chief Accountant", "Omar Haddad", profile),
        " ".join(letter_text.cover_letter_paragraphs("Acme", "Chief Accountant", profile)),
    ]
    for t in texts:
        low = t.lower()
        assert "ifrs" in low
        for word in ("code", "software", "microservice", "api", "java", "stack", "engineering"):
            assert word not in low.split() and word not in low, (word, t)


# ---------------------------------------------------------------- matching for any profession

ACCOUNTANT_PROFILE = {
    "name": "Omar Haddad", "domain": "finance_accounting", "target_titles": ["Senior Accountant"],
    "core_stack": ["IFRS", "Consolidation", "Payroll", "Tax", "Excel"], "keywords": ["ifrs", "consolidation"],
    "experience_years": 7, "target_experience_level": "senior", "current_location": "Rabat, Morocco",
    "target_locations": ["Morocco"],
}


def _score(job, profile=ACCOUNTANT_PROFILE):
    from src.evaluation.heuristic_scorer import evaluate_heuristic
    return evaluate_heuristic({"id": 1, "company": "Acme", "is_remote": False, "location": "Casablanca, Morocco", **job}, profile)


def test_programming_job_is_a_mismatch_for_an_accountant():
    r = _score({"title": "Senior Data Engineer, Credit Reporting", "is_remote": True, "location": "Remote",
                "description": "Build pipelines in Python. Python, Airflow, SQL. Credit reporting, Excel exports, tax data. " * 3})
    assert r["score"] <= 55 and "Programming role" in r["reason"]


def test_french_and_english_accounting_titles_match():
    for title in ("Comptable confirmé", "Chief Accountant (H/F)", "Management Accountant"):
        r = _score({"title": title, "description": ""})
        assert r["score"] >= 45, (title, r["score"], r["reason"])
        assert "management" not in r["reason"].lower()


def test_accounting_job_with_description_is_a_real_match():
    desc = ("We are hiring a Senior Accountant in Casablanca to lead month-end close and consolidation under IFRS, "
            "payroll control and tax declarations. 5+ years of experience. Advanced Excel.")
    assert _score({"title": "Senior Accountant", "description": desc})["score"] >= 65


def test_public_feeds_keep_only_jobs_for_the_users_titles():
    from src.ingestion.public_sources import relevant_to_titles
    rows = [{"title": "Senior Software Engineer"}, {"title": "Chief Accountant"}, {"title": "Payroll Specialist"},
            {"title": "Senior Backend Engineer (Python)"}]
    assert [r["title"] for r in relevant_to_titles(rows, ["Senior Accountant"])] == ["Chief Accountant"]
    assert [r["title"] for r in relevant_to_titles(rows, ["Python Developer"])] == ["Senior Backend Engineer (Python)"]


def test_ranking_uses_each_jobs_owner_not_the_global_profile():
    from src.evaluation.prefilter import relevance_score
    job = {"title": "Chief Accountant", "raw_description": "IFRS consolidation and payroll", "location": "Casablanca"}
    dev = {"target_titles": ["Python Developer"], "core_stack": ["Python", "Django"], "keywords": ["python"]}
    assert relevance_score(job, ACCOUNTANT_PROFILE) > relevance_score(job, dev)


# ---------------------------------------------------------------- one person can't touch another's jobs

def _job_for(uid: int) -> int:
    from src.storage.models import JobPosting
    with get_session() as s:
        j = JobPosting(user_id=uid, title="Private Job", company="PrivateCo", location="Rabat",
                       dedup_hash=secrets.token_hex(16), source_site="test", job_url="https://example.com/p")
        s.add(j); s.commit(); return j.id


@pytest.mark.parametrize("method,path,body", [
    ("PATCH", "/api/jobs/{id}/stage", {"stage": "applied"}),
    ("POST", "/api/jobs/{id}/record_application", {"channel": "email"}),
    ("GET", "/api/jobs/{id}/ml_match", None),
    ("GET", "/api/jobs/{id}/motivation_letter/preview", None),
    ("GET", "/api/jobs/{id}/motivation_letter/download", None),
    ("POST", "/api/actions/resend_application", "job"),
])
def test_other_peoples_jobs_are_invisible(method, path, body):
    from src.storage.models import JobPosting
    owner, _ = _new_user()
    _, other = _new_user()
    job_id = _job_for(owner)
    if body == "job":
        body = {"job_id": job_id}
    r = other.request(method, path.replace("{id}", str(job_id)), json=body)
    assert r.status_code == 404
    with get_session() as s:
        assert s.get(JobPosting, job_id).pipeline_stage.value == "discovered"


def test_owner_can_still_update_their_job():
    owner_id, owner = _new_user()
    job_id = _job_for(owner_id)
    assert owner.patch(f"/api/jobs/{job_id}/stage", json={"stage": "applied"}).status_code == 200


def test_inbox_check_only_reads_the_callers_mailbox(monkeypatch):
    from src.inbox import inbox_monitor
    opened = []
    monkeypatch.setattr(inbox_monitor, "_fetch_unseen_messages", lambda **kw: opened.append(kw.get("user") or "SERVER") or [])
    uid, client = _new_user()
    other_id, _ = _new_user()
    with get_session() as s:
        for u, mail in ((uid, "me@example.com"), (other_id, "other@example.com")):
            st = s.query(UserSetting).filter_by(user_id=u).first() or UserSetting(user_id=u)
            st.sender_email, st.imap_password = mail, "app-pass"
            s.add(st)
        s.commit()
    assert client.post("/api/actions/check_inbox").status_code == 200
    assert opened == ["me@example.com"]


def test_free_scorer_scores_every_new_job(monkeypatch):
    from src.ai.service import AIService
    monkeypatch.setattr(settings, "ai_provider", "heuristic")
    monkeypatch.setattr(settings, "ai_fallback_providers", "heuristic")
    assert AIService.uses_paid_or_remote_ai() is False
    monkeypatch.setattr(settings, "ai_provider", "ollama")
    assert AIService.uses_paid_or_remote_ai() is True


# ---------------------------------------------------------------- each person chooses where forms are filled in

@pytest.mark.parametrize("url,cfg,server,expected", [
    ("https://boards.greenhouse.io/acme/jobs/1", {}, True, False),                                  # nobody opted in
    ("https://boards.greenhouse.io/acme/jobs/1", {"auto_apply_web_enabled": True}, True, True),
    ("https://boards.greenhouse.io/acme/jobs/1", {"auto_apply_web_enabled": True}, False, False),   # installation says no
    ("https://www.linkedin.com/jobs/view/1", {"auto_apply_web_enabled": True}, True, False),        # company forms != LinkedIn
    ("https://www.linkedin.com/jobs/view/1", {"auto_apply_linkedin_enabled": True}, True, True),
    ("https://ma.indeed.com/viewjob?jk=1", {}, True, False),
    ("https://ma.indeed.com/viewjob?jk=1", {"auto_apply_indeed_enabled": "true"}, True, True),
])
def test_browser_applying_needs_the_persons_own_choice(monkeypatch, url, cfg, server, expected):
    from src.application.auto_apply import browser_apply_allowed
    monkeypatch.setattr(settings, "auto_apply_web_enabled", server)
    assert browser_apply_allowed(url, cfg) is expected


def test_new_user_has_every_site_switched_off():
    uid, _ = _new_user()
    eff = get_user_effective_settings(user_id=uid)
    assert not eff["auto_apply_web_enabled"] and not eff["auto_apply_linkedin_enabled"] and not eff["auto_apply_indeed_enabled"]
    assert eff["auto_apply_mode"] in ("draft", "off")


def test_company_forms_choice_is_saved_from_setup(monkeypatch):
    monkeypatch.setattr(settings, "auto_apply_web_enabled", True)
    uid, client = _new_user()
    assert client.post("/api/user/quick_onboard", json={"company_forms_enabled": True}).status_code == 200
    assert client.get("/api/user/setup_status").json()["settings"]["company_forms_enabled"] is True
    assert get_user_effective_settings(user_id=uid)["auto_apply_web_enabled"] is True
    client.post("/api/user/quick_onboard", json={"company_forms_enabled": False})
    assert get_user_effective_settings(user_id=uid)["auto_apply_web_enabled"] is False


def test_launcher_upgrades_old_draft_only_installs(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("jobest_start", "start.py")
    start = importlib.util.module_from_spec(spec); spec.loader.exec_module(start)
    monkeypatch.setattr(start, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(start, "DATA", tmp_path / "data")
    # Installed with the earlier launcher: drafts only
    (tmp_path / ".env").write_text("ADMIN_EMAIL=a@example.com\nAUTO_APPLY_MODE=draft\nOUTBOUND_SEND_ENABLED=false\n"
                                   "AUTO_APPLY_WEB_ENABLED=false\nAUTH_SECRET_KEY=" + "x" * 40 + "\nN8N_WEBHOOK_SECRET=y\n")
    start.ensure_env(reset_password=False)
    env = start.read_env()
    assert env["AUTO_APPLY_MODE"] == "send" and env["OUTBOUND_SEND_ENABLED"] == "true" and env["JOBESTHUB_SETUP_VERSION"] == "2"
    # Someone who deliberately chose drafts after that keeps their choice
    start.set_env_values({"AUTO_APPLY_MODE": "draft"})
    start.ensure_env(reset_password=False)
    assert start.read_env()["AUTO_APPLY_MODE"] == "draft"
