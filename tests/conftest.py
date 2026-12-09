"""Shared test setup."""
import pytest


@pytest.fixture(scope="session", autouse=True)
def seeded_primary_profile():
    """Give a fresh database the primary candidate profile (#1) that a real install has.

    Several tests read the active/global profile (CANDIDATE_PROFILE, SEARCH_MATRIX). Without this,
    they depend on whatever an earlier test happened to leave behind.
    """
    from src.candidate.profile_manager import create_profile
    from src.storage.db import get_session, init_db
    from src.storage.models import CandidateProfile

    init_db()
    with get_session() as session:
        if session.query(CandidateProfile).count() == 0:
            create_profile(
                data={
                    "name": "Primary Test Candidate",
                    "headline": "Software Engineer",
                    "target_titles": ["Software Engineer", "Backend Developer"],
                    "core_stack": ["Python", "FastAPI", "SQL", "Docker"],
                    "keywords": ["python", "backend", "api"],
                    "target_locations": ["Remote", "Germany"],
                    "experience_years": 3,
                    "is_active": True,
                },
                session=session,
            )
            session.commit()
