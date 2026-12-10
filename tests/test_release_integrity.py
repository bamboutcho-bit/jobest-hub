from pathlib import Path


def test_dockerfile_is_lightweight():
    p = Path("Dockerfile.microservices") if Path("Dockerfile.microservices").exists() else Path("Dockerfile")
    text = p.read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in text
    # The browser is only added for the single-container local setup (INSTALL_BROWSER=1), never by default
    assert "ARG INSTALL_BROWSER=0" in text
    install_lines = [line for line in text.splitlines() if "playwright install" in line]
    assert install_lines and all('"$INSTALL_BROWSER" = "1"' in line for line in install_lines)


def test_compose_has_dedicated_services():
    p = Path("docker-compose.microservices.yml") if Path("docker-compose.microservices.yml").exists() else Path("docker-compose.yml")
    text = p.read_text(encoding="utf-8")
    for service in ("postgres:", "ollama:", "ollama-init:", "browser:", "app:", "inbox_monitor:", "dashboard:"):
        assert service in text
    assert "ws://browser:3000/" in text


def test_remote_queries_do_not_send_invalid_indeed_country():
    from src.candidate.profile_manager import generate_search_matrix
    # An explicit profile: the result must not depend on whichever profile other tests left in the database
    profile = {"target_titles": ["Senior Accountant", "Python Developer"], "target_locations": ["Remote", "Morocco"],
               "current_location": "Rabat, Morocco", "core_stack": ["IFRS"], "keywords": []}
    remote = [q for q in generate_search_matrix(profile) if q.get("is_remote")]
    assert remote
    assert all(q.get("sites") and "indeed" not in q["sites"] and "glassdoor" not in q["sites"] for q in remote)


def test_candidate_profile_file_is_present():
    assert Path("candidate_data/profile.json").is_file()
