"""SQLAlchemy engine/session factory plus additive migrations."""
from contextlib import contextmanager

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from config.settings import settings
from src.storage.models import Base

import socket
from pathlib import Path
from urllib.parse import urlparse

def _is_db_reachable(url: str) -> bool:
    if not url or url.startswith("sqlite"):
        return True
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            return False
        if host in ("postgres", "db", "database") and not Path("/.dockerenv").is_file():
            return False
        port = parsed.port or (5432 if "postgres" in (parsed.scheme or "") else 3306)
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except Exception:
        return False

_FALLBACK_SQLITE = "sqlite:///./jobsearch_local.db"


def _is_production() -> bool:
    return (settings.app_environment or "").strip().lower() == "production"


def _wait_for_db(url: str) -> bool:
    """Production waits up to DB_WAIT_SECONDS (default 60) for the database server, e.g. Postgres starting in Docker."""
    import os
    import time
    deadline = time.monotonic() + (int(os.environ.get("DB_WAIT_SECONDS", "60")) if _is_production() else 0)
    while True:
        if _is_db_reachable(url):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(2)


def _sqlite_engine(url: str = _FALLBACK_SQLITE):
    return create_engine(url, pool_pre_ping=True, connect_args={"check_same_thread": False, "timeout": 30})


def _no_silent_fallback(exc: Exception | None = None) -> None:
    """Switching to an empty local file would hide everyone's data and split new data across two databases."""
    import logging
    msg = (f"Database at {_redacted(settings.database_url)} is unreachable"
           + (f" ({exc})" if exc else "") + ".")
    if _is_production():
        raise RuntimeError(msg + " Start the database (or fix DATABASE_URL) and restart the app.")
    logging.getLogger("src.storage.db").warning("%s Development mode: using local SQLite file jobsearch_local.db instead.", msg)


def _redacted(url: str) -> str:
    try:
        parsed = urlparse(url)
        return url.replace(parsed.password, "***") if parsed.password else url
    except Exception:
        return "DATABASE_URL"


if _wait_for_db(settings.database_url):
    _target_url = settings.database_url
else:
    _no_silent_fallback()
    _target_url = _FALLBACK_SQLITE

try:
    if _target_url.startswith("sqlite"):
        _engine = _sqlite_engine(_target_url)
    else:
        _engine = create_engine(_target_url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
        with _engine.connect() as _test_conn:
            _engine.dialect.initialize(_test_conn)
except Exception as _db_exc:
    if _target_url.startswith("sqlite"):
        raise
    _no_silent_fallback(_db_exc)
    _engine = _sqlite_engine()
_SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _additive_migrations() -> None:
    inspector = inspect(_engine)
    migrations = {
        "job_postings": {
            "search_location": "VARCHAR(255)",
            "source_query": "VARCHAR(120)",
            "source_sites": "TEXT",
            "job_url_direct": "TEXT",
            "application_url": "TEXT",
            "company_url": "TEXT",
            "application_emails": "TEXT",
            "ai_relevance_score": "INTEGER",
            "evaluation_method": "VARCHAR(30)",
            "application_subject": "VARCHAR(998)",
            "application_email_body": "TEXT",
            "application_status": "VARCHAR(50) DEFAULT 'not_attempted'",
            "application_error": "TEXT",
            "application_attempted_at": "TIMESTAMP",
            "resume_attached": "BOOLEAN DEFAULT FALSE",
            "application_screenshot_path": "TEXT",
            "continent": "VARCHAR(40)",
            "experience_level": "VARCHAR(40)",
            "experience_years_required": "INTEGER",
            "degree_required": "VARCHAR(60)",
            "degree_matched": "BOOLEAN",
            "visa_category": "VARCHAR(60)",
            "relocation_detected": "BOOLEAN DEFAULT FALSE",
            "user_id": "INTEGER",
        },
        "pipeline_runs": {
            "updated_at": "TIMESTAMP",
            "phase": "VARCHAR(40) DEFAULT 'starting'",
            "progress_pct": "INTEGER DEFAULT 0",
            "current_task": "TEXT",
            "total_queries": "INTEGER DEFAULT 0",
            "completed_queries": "INTEGER DEFAULT 0",
            "raw_scraped_live": "INTEGER DEFAULT 0",
            "new_postings_live": "INTEGER DEFAULT 0",
            "evaluated_live": "INTEGER DEFAULT 0",
            "applications_sent": "INTEGER DEFAULT 0",
            "application_failures": "INTEGER DEFAULT 0",
            "application_manual": "INTEGER DEFAULT 0",
            "scrape_queries_json": "TEXT",
            "user_id": "INTEGER",
        },
        "inbox_messages": {
            "message_id": "VARCHAR(998)", "imap_uid": "VARCHAR(64)", "status": "VARCHAR(20)",
            "subject": "VARCHAR(998)", "sender_email": "VARCHAR(255)", "reason": "TEXT",
            "user_id": "INTEGER", "job_id": "INTEGER",
        },
        "email_events": {
            "in_reply_to": "VARCHAR(998)", "references": "TEXT", "sender_email": "VARCHAR(255)",
            "recipient_email": "VARCHAR(255)", "imap_uid": "VARCHAR(64)", "email_type": "VARCHAR(30) DEFAULT 'other' NOT NULL",
        },
        "outbound_messages": {
            "idempotency_key": "VARCHAR(255)", "job_id": "INTEGER", "email_type": "VARCHAR(30)",
            "recipient_email": "VARCHAR(255)", "subject": "VARCHAR(998)", "message_id": "VARCHAR(998)",
            "status": "VARCHAR(20)", "failure_reason": "TEXT", "created_at": "TIMESTAMP", "sent_at": "TIMESTAMP", "updated_at": "TIMESTAMP",
            "user_id": "INTEGER",
        },
        "outbound_suppressions": {
            "recipient_email": "VARCHAR(255)", "domain": "VARCHAR(255)", "reason": "VARCHAR(50)",
            "details": "TEXT", "created_at": "TIMESTAMP",
            "user_id": "INTEGER",
        },
        "freelance_leads": {
            "budget_estimate": "VARCHAR(120)", "currency": "VARCHAR(10)", "project_scope": "TEXT",
            "match_score": "INTEGER", "evaluation_reason": "TEXT", "evaluated": "BOOLEAN DEFAULT FALSE",
            "is_spam": "BOOLEAN DEFAULT FALSE",
            "pitch_subject": "VARCHAR(998)", "pitch_body": "TEXT",
            "pitch_status": "VARCHAR(20) DEFAULT 'not_generated'",
            "last_contact_at": "TIMESTAMP", "follow_up_count": "INTEGER DEFAULT 0",
            "next_follow_up_due": "TIMESTAMP",
            "offer_amount": "VARCHAR(120)", "offer_terms": "TEXT", "counter_offer_notes": "TEXT",
            "updated_at": "TIMESTAMP",
            "user_id": "INTEGER",
        },
        "freelance_messages": {
            "subject": "VARCHAR(998)", "body": "TEXT", "sent_at": "TIMESTAMP",
        },
        "candidate_profiles": {
            "calendar_url": "VARCHAR(500)",
            "degree_level": "VARCHAR(60) DEFAULT 'bachelor'",
            "target_experience_level": "VARCHAR(40) DEFAULT 'entry'",
            "user_id": "INTEGER",
            "domain": "VARCHAR(60)",
        },
        "user_settings": {
            "automation_enabled": "BOOLEAN DEFAULT FALSE",
        },
        "support_messages": {
            "user_id": "INTEGER",
            "sender_role": "VARCHAR(20) DEFAULT 'user'",
            "sender_name": "VARCHAR(255)",
            "admin_id": "INTEGER",
            "message": "TEXT",
            "language": "VARCHAR(20)",
            "is_read_by_user": "BOOLEAN DEFAULT TRUE",
            "is_read_by_admin": "BOOLEAN DEFAULT FALSE",
            "created_at": "TIMESTAMP",
        },
        "subscription_payments": {
            "amount_usd": "FLOAT",
            "currency": "VARCHAR(10) DEFAULT 'USD'",
            "receipt_image_path": "VARCHAR(500)",
        },
    }
    with _engine.begin() as conn:
        tables = set(inspector.get_table_names())
        for table, columns in migrations.items():
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
                    if (table, name) == ("user_settings", "automation_enabled"):
                        # Accounts that existed before this switch keep running as they did.
                        conn.execute(text("UPDATE user_settings SET automation_enabled = TRUE"))


_db_initialized = False


def init_db() -> None:
    global _engine, _SessionLocal, _db_initialized
    if not str(_engine.url).startswith("sqlite"):
        try:
            with _engine.connect():
                pass
        except Exception as exc:
            _no_silent_fallback(exc)
            _engine = _sqlite_engine("sqlite:///jobsearch_local.db")
            _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    if "sqlite" in str(_engine.url):
        with _engine.connect() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL;"))
            conn.execute(text("PRAGMA busy_timeout=30000;"))
    Base.metadata.create_all(bind=_engine)
    _additive_migrations()
    _seed_default_admin()
    try:
        from src.storage.plans import seed_default_plans_and_gateways
        with _SessionLocal() as session:
            seed_default_plans_and_gateways(session)
    except Exception as plan_seed_exc:
        import logging
        logging.getLogger("src.storage.db").warning("Default plans/gateways seed skipped: %s", plan_seed_exc)
    _db_initialized = True


def _seed_default_admin() -> None:
    """Ensure the admin account from .env exists and has the correct password."""
    try:
        from src.storage.models import User, UserRole
        from src.auth.service import hash_password
        admin_email = (settings.admin_email or "admin@autohunt.internal").strip().lower()
        admin_password = settings.admin_password or settings.dashboard_password
        if not admin_password:
            # Never create an admin with a guessable password; set ADMIN_PASSWORD to get one.
            return
        with _SessionLocal() as session:
            # Look up by email first
            admin_user = session.query(User).filter(User.email == admin_email).first()
            if admin_user:
                # Sync password and ensure admin role
                admin_user.password_hash = hash_password(admin_password)
                admin_user.role = UserRole.ADMIN.value
                admin_user.is_active = True
                admin_user.is_verified = True
                if not admin_user.current_plan:
                    admin_user.current_plan = "pro"
                if not admin_user.daily_apply_limit or admin_user.daily_apply_limit <= 0:
                    admin_user.daily_apply_limit = 150
                session.commit()
            else:
                # Also check for any existing admin (legacy)
                legacy_admin = session.query(User).filter(User.role == UserRole.ADMIN.value).first()
                if not legacy_admin:
                    admin_user = User(
                        email=admin_email,
                        full_name="Platform Administrator",
                        password_hash=hash_password(admin_password),
                        role=UserRole.ADMIN.value,
                        is_active=True,
                        is_verified=True,
                        auth_provider="local",
                        current_plan="pro",
                        daily_apply_limit=150,
                    )
                    session.add(admin_user)
                    session.commit()
    except Exception as exc:
        import logging
        logging.getLogger("src.storage.db").warning("Default admin seed skipped: %s", exc)


@contextmanager
def get_session():
    global _db_initialized
    if not _db_initialized:
        init_db()
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
