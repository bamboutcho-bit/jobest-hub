"""Is a user's profile complete enough to run the automation for them?

One definition shared by the setup checklist in the dashboard, the "Run" button and the scheduler, so
nobody gets jobs searched, scored or drafted from a half-filled (or someone else's) profile.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from src.storage.db import get_session
from src.storage.models import CandidateProfile, UserSetting

# id, label, why it matters, required?
STEPS: list[tuple[str, str, str, bool]] = [
    ("cv", "Upload your CV", "Your CV fills the profile and is attached to applications.", True),
    ("titles", "Job titles you want", "Used to search the job boards.", True),
    ("skills", "Your key skills", "Used to score each job against your profile.", True),
    ("locations", "Where you want to work", "Countries, cities or Remote.", True),
    ("current_location", "Where you live", "Used to skip jobs restricted to other countries.", True),
    ("contact", "Your name and contact details", "Shown in your applications.", True),
    ("sender", "Email account for sending", "Only needed to send applications; drafts work without it.", False),
]


def _has_resume(profile: dict[str, Any]) -> bool:
    return bool((profile.get("resume_path") or "").strip() or len((profile.get("resume_text") or "").strip()) > 200)


def check_profile(profile: dict[str, Any] | None, user_setting: UserSetting | None = None,
                  account_email: str = "") -> dict[str, Any]:
    p = profile or {}
    done = {
        "cv": _has_resume(p),
        "titles": bool([t for t in p.get("target_titles") or [] if str(t).strip()]),
        "skills": len([s for s in p.get("core_stack") or [] if str(s).strip()]) >= 3,
        "locations": bool([loc for loc in p.get("target_locations") or [] if str(loc).strip()]),
        "current_location": bool((p.get("current_location") or "").strip()),
        "contact": bool((p.get("name") or "").strip()) and bool(
            account_email or (user_setting and (user_setting.sender_email or user_setting.alert_email))),
        "sender": bool(user_setting and user_setting.sender_email and user_setting.smtp_password),
    }
    steps = [{"id": sid, "label": label, "help": why, "required": req, "done": done[sid]}
             for sid, label, why, req in STEPS]
    required = [s for s in steps if s["required"]]
    missing = [s["label"] for s in required if not s["done"]]
    return {
        "ready": not missing,
        "missing": missing,
        "steps": steps,
        "percent": int(100 * sum(s["done"] for s in required) / len(required)),
        "automation_enabled": bool(user_setting and user_setting.automation_enabled),
        "can_send": done["sender"],
    }


def user_readiness(user_id: int, session=None) -> dict[str, Any]:
    from src.candidate.profile_manager import get_active_profile
    from src.storage.models import User

    def _run(s):
        profile = get_active_profile(user_id=user_id, session=s)
        if not profile.get("id"):
            profile = {}
        us = s.scalar(select(UserSetting).where(UserSetting.user_id == user_id))
        user = s.get(User, user_id)
        return check_profile(profile, us, account_email=(user.email if user else ""))

    if session is not None:
        return _run(session)
    with get_session() as s:
        return _run(s)


def users_ready_for_automation() -> list[int]:
    """Active users whose profile is complete AND who switched the automation on."""
    from src.storage.models import User
    ids: list[int] = []
    with get_session() as s:
        users = s.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id)).all()
        for u in users:
            has_profile = s.scalar(select(CandidateProfile.id).where(CandidateProfile.user_id == u.id).limit(1))
            if not has_profile:
                continue
            r = user_readiness(u.id, session=s)
            if r["ready"] and r["automation_enabled"]:
                ids.append(u.id)
    return ids
