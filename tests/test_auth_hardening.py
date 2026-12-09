"""Regression tests for authentication and tenant-isolation hardening."""
import json
import secrets
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from config.settings import Settings, settings
from src.auth import service as auth_service
from src.auth.service import create_session_token
from src.dashboard.app import app
from src.storage.db import get_session, init_db
from src.storage.models import JobPosting, PipelineRun, User, UserRole


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


def _make_user(role: str = UserRole.USER.value) -> tuple[int, str]:
    email = f"hardening_{secrets.token_hex(6)}@example.com"
    with get_session() as session:
        user = User(email=email, password_hash="x", full_name="T", role=role, is_active=True)
        session.add(user)
        session.commit()
        return user.id, email


def _client_for(user_id: int, email: str, role: str = UserRole.USER.value) -> TestClient:
    client = TestClient(app)
    client.headers["Authorization"] = f"Bearer {create_session_token(user_id, email, role)}"
    return client


def _make_job(owner_id: int | None) -> int:
    with get_session() as session:
        job = JobPosting(
            title="Engineer",
            company="Acme",
            job_url=f"https://example.com/job/{secrets.token_hex(8)}",
            source_site="test",
            user_id=owner_id,
            dedup_hash=secrets.token_hex(16),
        )
        session.add(job)
        session.commit()
        return job.id


# --- 1. Google login -------------------------------------------------------------------------

def test_google_login_rejects_bare_email():
    victim_id, victim_email = _make_user(UserRole.ADMIN.value)
    resp = TestClient(app).post("/api/auth/google", json={"email": victim_email})
    assert resp.status_code == 400
    assert "session_token" not in resp.cookies


def _tokeninfo_response(payload: dict):
    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(payload).encode()

    return _Resp()


def test_google_token_for_another_app_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "our-client.apps.googleusercontent.com")
    payload = {"aud": "someone-else.apps.googleusercontent.com", "iss": "accounts.google.com",
               "email": "a@example.com", "email_verified": "true", "sub": "1"}
    with patch.object(auth_service.urllib.request, "urlopen", return_value=_tokeninfo_response(payload)):
        assert auth_service.verify_google_id_token("tok") is None


def test_google_token_for_our_app_is_accepted(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "our-client.apps.googleusercontent.com")
    payload = {"aud": "our-client.apps.googleusercontent.com", "iss": "https://accounts.google.com",
               "email": "a@example.com", "email_verified": "true", "sub": "1"}
    with patch.object(auth_service.urllib.request, "urlopen", return_value=_tokeninfo_response(payload)):
        assert auth_service.verify_google_id_token("tok")["email"] == "a@example.com"


def test_google_login_disabled_without_client_id(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "")
    with patch.object(auth_service.urllib.request, "urlopen") as urlopen:
        assert auth_service.verify_google_id_token("tok") is None
        urlopen.assert_not_called()


# --- 2. Default secrets ----------------------------------------------------------------------

def test_auth_secret_is_not_derived_from_dashboard_password():
    import hashlib
    derived = hashlib.sha256((settings.dashboard_password + "_autohunt_secret_salt_2026").encode()).hexdigest()
    assert auth_service._AUTH_SECRET != derived


def test_production_settings_flag_default_secrets():
    s = Settings(_env_file=None, dashboard_password="local-admin-change-me", admin_password="changeme",
                 auth_secret_key="", n8n_webhook_secret="n8n-secret-token")
    problems = " ".join(s.insecure_production_settings())
    for name in ("AUTH_SECRET_KEY", "DASHBOARD_PASSWORD", "ADMIN_PASSWORD", "N8N_WEBHOOK_SECRET"):
        assert name in problems


def test_production_settings_accept_real_secrets():
    s = Settings(_env_file=None, dashboard_password=secrets.token_urlsafe(24), admin_password=secrets.token_urlsafe(24),
                 auth_secret_key=secrets.token_urlsafe(48), n8n_webhook_secret="")
    assert s.insecure_production_settings() == []


@pytest.mark.parametrize("path", ["/api/webhooks/n8n/new-matches", "/api/webhook/n8n/new-matches"])
def test_n8n_webhooks_disabled_without_secret(monkeypatch, path):
    monkeypatch.setattr(settings, "n8n_webhook_secret", "")
    resp = TestClient(app).get(path, headers={"x-webhook-secret": "n8n-secret-token"})
    assert resp.status_code == 503


@pytest.mark.parametrize("path", ["/api/webhooks/n8n/new-matches", "/api/webhook/n8n/new-matches"])
def test_n8n_webhooks_require_matching_secret(monkeypatch, path):
    monkeypatch.setattr(settings, "n8n_webhook_secret", "s3cret-value")
    client = TestClient(app)
    assert client.get(path, headers={"x-webhook-secret": "wrong"}).status_code == 401
    assert client.get(f"{path}?secret=s3cret-value").status_code == 401  # query string no longer accepted
    assert client.get(path, headers={"x-webhook-secret": "s3cret-value"}).status_code == 200


# --- 3. Ownership checks ---------------------------------------------------------------------

def test_screenshot_of_other_users_job_is_hidden():
    owner_id, _ = _make_user()
    other_id, other_email = _make_user()
    job_id = _make_job(owner_id)
    client = _client_for(other_id, other_email)
    assert client.get(f"/api/jobs/{job_id}/screenshot").status_code == 404
    resp = client.post(f"/api/jobs/{job_id}/screenshot", content=b"\x89PNG fake", headers={"content-type": "image/png"})
    assert resp.status_code == 404


def test_run_events_of_other_users_run_are_hidden():
    owner_id, _ = _make_user()
    other_id, other_email = _make_user()
    with get_session() as session:
        run = PipelineRun(user_id=owner_id, status="success")
        session.add(run)
        session.commit()
        run_id = run.id
    assert _client_for(other_id, other_email).get(f"/api/runs/{run_id}/events").status_code == 404


def test_re_evaluate_batch_only_touches_callers_jobs():
    owner_id, _ = _make_user()
    other_id, other_email = _make_user()
    job_id = _make_job(owner_id)
    resp = _client_for(other_id, other_email).post("/api/jobs/re_evaluate_batch")
    assert resp.status_code == 200
    with get_session() as session:
        assert not session.get(JobPosting, job_id).evaluated


def test_portal_cookie_never_borrowed_from_another_account(monkeypatch):
    from src.application.web_apply import _owner_session_cookie
    user_id, _ = _make_user()
    admin_id, _ = _make_user(UserRole.ADMIN.value)
    monkeypatch.setattr(settings, "linkedin_cookie", "OPERATOR_COOKIE_VALUE")
    effective = {"linkedin_cookie": "OPERATOR_COOKIE_VALUE", "custom_env": {}}
    # Regular user without their own cookie: no cookie at all, not the operator's.
    assert _owner_session_cookie(user_id, {}, effective, "linkedin_cookie", "LINKEDIN_COOKIE", "OPERATOR_COOKIE_VALUE") == ""
    # Their own stored cookie is used.
    own = {"linkedin_cookie": "OPERATOR_COOKIE_VALUE", "custom_env": {"LINKEDIN_COOKIE": "USER_COOKIE"}}
    assert _owner_session_cookie(user_id, {}, own, "linkedin_cookie", "LINKEDIN_COOKIE", "OPERATOR_COOKIE_VALUE") == "USER_COOKIE"
    # The operator (admin) still gets the .env cookie.
    assert _owner_session_cookie(admin_id, {}, effective, "linkedin_cookie", "LINKEDIN_COOKIE", "OPERATOR_COOKIE_VALUE") == "OPERATOR_COOKIE_VALUE"


# --- 4. Server-side logout -------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [("post", "/api/auth/logout"), ("get", "/api/auth/logout"), ("get", "/logout")])
def test_logout_revokes_token_everywhere(method, path):
    user_id, email = _make_user()
    token = create_session_token(user_id, email, UserRole.USER.value)
    bearer = {"Authorization": f"Bearer {token}"}
    client = TestClient(app, follow_redirects=False)
    assert client.get("/api/auth/me", headers=bearer).status_code == 200

    client.cookies.set("session_token", token)
    getattr(client, method)(path)

    # A copy of the token kept elsewhere (stolen cookie, script, other tab) no longer works.
    fresh = TestClient(app)
    assert fresh.get("/api/auth/me", headers=bearer).status_code == 401
    fresh.cookies.set("session_token", token)
    assert fresh.get("/api/auth/me").status_code == 401


def test_logout_only_revokes_that_session():
    user_id, email = _make_user()
    phone = create_session_token(user_id, email, UserRole.USER.value)
    laptop = create_session_token(user_id, email, UserRole.USER.value)
    TestClient(app).post("/api/auth/logout", headers={"Authorization": f"Bearer {phone}"})
    assert TestClient(app).get("/api/auth/me", headers={"Authorization": f"Bearer {laptop}"}).status_code == 200


def test_tampered_token_cannot_be_used_to_revoke():
    from src.auth.service import revoke_session_token
    assert revoke_session_token("not-a-token") is False
    assert revoke_session_token(None) is False
