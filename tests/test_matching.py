"""Job matching: each case mirrors a real mismatch seen in a dry run against live job boards."""
import pytest

from src.evaluation import match_rules as mr
from src.evaluation.heuristic_scorer import evaluate_heuristic

THRESHOLD = 65  # default min_match_score / auto_apply_min_score

PYTHON_DEV = {
    "name": "Test Candidate",
    "target_titles": ["Backend Engineer", "Python Developer", "Data Engineer"],
    "core_stack": ["Python", "Django", "FastAPI", "PostgreSQL", "Docker", "AWS", "Airflow", "Redis", "CI/CD", "Git"],
    "keywords": ["python", "django", "fastapi", "rest api"],
    "experience_years": 4,
    "target_experience_level": "mid",
    "degree_level": "master",
    "current_location": "Casablanca, Morocco",
    "target_locations": ["Remote", "Europe", "Morocco"],
}

LONG = " We value ownership, clear communication and a collaborative remote culture." * 4


def score(job, profile=PYTHON_DEV):
    job = {"id": 1, "company": "Acme", "is_remote": True, "location": "Remote", **job}
    return evaluate_heuristic(job, profile)


def test_good_python_backend_job_matches():
    r = score({"title": "Backend Engineer - Python/Django",
               "description": "Build REST APIs with Python, Django and FastAPI on PostgreSQL and Redis, "
                              "deployed with Docker on AWS. 3+ years of experience." + LONG})
    assert r["score"] >= 85


def test_java_in_title_is_not_a_match_despite_shared_tools():
    r = score({"title": "Senior Developer Java/Spring",
               "description": "Microservices with Java and Spring, Docker, AWS, Kubernetes, CI/CD, Git, Agile." + LONG})
    assert r["score"] <= 40
    assert "Language mismatch" in r["reason"]


def test_java_dominant_description_with_generic_title():
    r = score({"title": "Senior Software Engineer",
               "description": "Deep expertise in Java backend development. Design services using Java, Spring "
                              "and Kafka on AWS with Docker and CI/CD." + LONG})
    assert r["score"] < THRESHOLD
    assert "Java" in r["reason"]


def test_candidate_language_listed_as_alternative_is_a_soft_penalty():
    hard = score({"title": "Senior Backend Engineer",
                  "description": "Our server team builds everything in TypeScript and Node.js. Node.js APIs, "
                                 "TypeScript services." + LONG})
    soft = score({"title": "Senior Backend Engineer",
                  "description": "Our server team builds everything in TypeScript and Node.js. We welcome "
                                 "engineers with production experience in Go, Python, Ruby or another backend "
                                 "language. Node.js APIs, TypeScript services." + LONG})
    assert "alternative" in soft["reason"]
    assert soft["score"] > hard["score"]


def test_generic_tool_overlap_alone_is_weak():
    r = score({"title": "Platform Specialist",
               "description": "Git, Agile, Scrum, Jira, CI/CD, REST API and microservices experience." + LONG})
    assert r["score"] < 40


@pytest.mark.parametrize("location,desc", [
    ("US Only", "Python and Django services."),
    ("Remote", "Python and Django services. Candidates must be based in the United States."),
    ("Remote", "Python and Django services. You must be authorized to work in the US."),
    ("Remote (US)", "Python and Django services."),
])
def test_region_restricted_jobs_are_not_eligible_from_morocco(location, desc):
    r = score({"title": "Python Developer", "location": location, "description": desc + LONG})
    assert r["score"] <= 25
    assert "Not eligible" in r["reason"]


def test_us_restriction_is_fine_for_a_us_candidate():
    us_dev = {**PYTHON_DEV, "current_location": "Austin, TX", "target_locations": ["Remote"]}
    r = score({"title": "Python Developer", "location": "US Only",
               "description": "Python, Django and FastAPI services on PostgreSQL." + LONG}, us_dev)
    assert r["score"] >= THRESHOLD


def test_remote_limited_to_far_region_vs_neighbouring_region():
    asia = score({"title": "Python Developer", "location": "Asia", "description": "Python, Django, FastAPI." + LONG})
    europe = score({"title": "Python Developer", "location": "Europe", "description": "Python, Django, FastAPI." + LONG})
    assert asia["score"] <= 25 and "Not eligible" in asia["reason"]
    assert europe["score"] > asia["score"] and "neighbouring region" in europe["reason"]


def test_management_role_capped_for_individual_contributor():
    r = score({"title": "Engineering Manager - Backend",
               "description": "Lead a team of Python engineers. Python, Django, FastAPI, PostgreSQL." + LONG})
    assert r["score"] <= 45 and "management" in r["reason"]


def test_internship_capped_for_experienced_candidate_but_not_for_beginner():
    job = {"title": "Python Developer Intern", "description": "Python, Django and FastAPI internship." + LONG}
    assert score(job)["score"] <= 40
    beginner = {**PYTHON_DEV, "experience_years": 0, "target_experience_level": "entry"}
    assert score(job, beginner)["score"] > 40


def test_far_more_experience_required_is_penalised():
    base = {"title": "Backend Engineer - Python",
            "description": "Python, Django, FastAPI, PostgreSQL, Redis services. {years} of experience." + LONG}
    ok = score({**base, "description": base["description"].format(years="3+ years")})
    far = score({**base, "description": base["description"].format(years="10+ years")})
    assert far["score"] <= ok["score"] - 20


def test_missing_description_is_scored_on_title_and_stays_below_auto_apply():
    r = score({"title": "Senior Python Backend Engineer", "location": "Morocco", "is_remote": False, "description": ""})
    assert 45 <= r["score"] < THRESHOLD
    assert "title only" in r["reason"]


def test_onsite_abroad_with_visa_sponsorship_is_not_penalised():
    desc = "Python, Django, FastAPI and PostgreSQL services. 3+ years of experience." + LONG
    sponsored = score({"title": "Python Developer", "location": "Berlin, Germany", "is_remote": False,
                       "description": desc + " Visa sponsorship available."})
    unsponsored = score({"title": "Python Developer", "location": "Tokyo, Japan", "is_remote": False,
                         "description": desc})
    assert sponsored["score"] >= THRESHOLD
    assert unsponsored["score"] <= sponsored["score"] - 20


def test_html_descriptions_are_cleaned():
    assert mr.clean_job_text("<p>Python &amp; Django</p><ul><li>FastAPI</li></ul>") == "Python & Django FastAPI"


@pytest.mark.parametrize("broken,fixed", [
    ("Engineering Manager â\x80\x93 Backend", "Engineering Manager – Backend"),
    ("DÃ©veloppeur", "Développeur"),
    ("Already fine — é", "Already fine — é"),
])
def test_mojibake_is_repaired(broken, fixed):
    assert mr.fix_mojibake(broken) == fixed


def test_title_match_ignores_generic_words():
    assert mr.title_fit("Senior Fullstack Developer NodeJS", ["Python Developer"])[0] == 0
    assert mr.title_fit("Backend Python", ["Python Developer"])[0] == 30
    assert mr.title_fit("Senior Backend Engineer", ["Backend Engineer"])[0] == 35


def test_ai_provider_scores_obey_the_same_eligibility_rules(monkeypatch):
    """A model may rate a 'US only' role highly; the location rule still caps it."""
    from src.evaluation import claude_client

    class FakeAI:
        def __init__(self, session=None):
            pass

        def generate(self, **kwargs):
            return {"match_score": 92, "reason": "Great Python fit", "visa_sponsorship_detected": False,
                    "key_skills_matched": ["Python"], "visa_status_notes": ""}

    monkeypatch.setattr(claude_client, "AIService", FakeAI)
    job = {"id": 1, "title": "Python Developer", "company": "Acme", "location": "US Only", "is_remote": True,
           "raw_description": "Python, Django and FastAPI services." + LONG}
    r = claude_client.evaluate_job(job, profile=PYTHON_DEV)
    assert r["match_score"] <= 25
    assert "Not eligible" in r["reason"]

    ok_job = {**job, "location": "Remote"}
    assert claude_client.evaluate_job(ok_job, profile=PYTHON_DEV)["match_score"] == 92  # no cap when eligible
