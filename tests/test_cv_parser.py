"""CV parsing must work for any candidate, not one hard-coded profile."""
import secrets
import zipfile
from datetime import date
from xml.sax.saxutils import escape

import pytest

from src.candidate.cv_ml_engine import TECH_TAXONOMY, analyze_cv_content, extract_cv_text
from src.candidate.cv_parser import parse_cv, predict_roles
from src.candidate.profile_manager import profile_updates_from_cv

TODAY = date(2026, 12, 9)

BACKEND_CV = """Yasmine El Idrissi
Backend Software Engineer (Python) | Casablanca, Morocco | Open to Remote / EU relocation
yasmine.test@example.com | +212 600 000 000 | linkedin.com/in/yasmine-test | github.com/yasmine-test
Summary
Backend engineer with 4 years of experience building REST APIs in Python. Looking for a mid-level
Backend Engineer or Python Developer role, remote or in Europe.
Experience
Backend Engineer — PayNorth (fintech), Casablanca  Mar 2023 – Present
• Designed FastAPI microservices on PostgreSQL and Redis, deployed with Docker on AWS.
Python Developer — DataSouk, Rabat  Jan 2021 – Feb 2023
• Built Django REST Framework APIs and ETL pipelines with Pandas and Airflow.
Education
Master's degree in Software Engineering — ENSIAS, Rabat  2018 – 2020
Bachelor's degree in Computer Science — Université Hassan II  2015 – 2018
Skills
Languages: Python, SQL, JavaScript, Bash
Frameworks: FastAPI, Django, Flask, Celery
Data & Infra: PostgreSQL, Redis, Docker, Kubernetes, AWS, Terraform, Airflow
Languages
Arabic (native), French (fluent), English (fluent, C1), Spanish (basic)
"""

FRONTEND_FR_CV = """Karim Benali
Développeur Frontend Senior | Lyon, France | karim.test@example.com | +33 6 00 00 00 00
Profil
Développeur front-end avec 7 ans d'expérience. À la recherche d'un poste de Lead Frontend Developer en télétravail.
Expérience professionnelle
Lead Frontend Developer — MaisonVerte, Lyon    Sept. 2021 – aujourd'hui
Migration Angular vers React et Next.js ; tests Cypress ; design system Figma et Tailwind CSS.
Développeur Web — Agence Pixel, Paris    Mars 2018 – Août 2021
Sites en Vue.js, JavaScript, HTML5 et CSS3.
Formation
Licence professionnelle Développement Web — Université Lyon 1    2015 – 2018
Compétences
React, TypeScript, JavaScript, Next.js, Redux, Vue.js, Angular, HTML5, CSS3, Tailwind CSS, Figma, Cypress, Git
Langues
Français : langue maternelle ; Anglais : courant (C1) ; Arabe : intermédiaire
"""

DATA_CV_NO_SECTIONS = """Lena Fischer
Data Engineer, Berlin, Germany
lena.test@example.com
Junior data engineer. Python, SQL, Spark, Airflow, dbt and BigQuery for batch ETL pipelines.
Data Engineer at StreamCo  06/2024 - present
"""


def test_backend_cv():
    a = parse_cv(BACKEND_CV, TECH_TAXONOMY, today=TODAY)
    assert a["name"] == "Yasmine El Idrissi"
    assert a["headline"] == "Backend Software Engineer (Python)"
    assert a["location"] == "Casablanca, Morocco"
    assert a["email"] == "yasmine.test@example.com"
    assert a["phone"] == "+212 600 000 000"
    assert a["linkedin"].endswith("linkedin.com/in/yasmine-test")
    assert a["degree_level"] == "master"
    assert a["experience_years"] == 4  # the candidate's own statement wins
    assert a["seniority"] == "mid"
    assert [e["role"] for e in a["experience"]] == ["Backend Engineer", "Python Developer"]
    assert a["experience"][0]["end"] == "present"
    for skill in ("Python", "FastAPI", "Django", "PostgreSQL", "Docker", "AWS", "Airflow"):
        assert skill in a["top_skills"]
    assert "Java" not in a["top_skills"] and "C" not in a["top_skills"]
    assert a["target_roles"][:2] == ["Backend Engineer", "Python Developer"]
    assert not any("Java" in r for r in a["target_roles"])
    assert a["languages"] == {"Arabic": "Native", "French": "Fluent", "English": "Fluent", "Spanish": "Basic"}
    assert a["target_locations"][:2] == ["Remote", "Europe"]
    assert "MIAGE" not in a["summary"] and a["summary"].startswith("Backend engineer")


def test_french_frontend_cv():
    a = parse_cv(FRONTEND_FR_CV, TECH_TAXONOMY, today=TODAY)
    assert a["name"] == "Karim Benali"
    assert a["location"] == "Lyon, France"
    assert a["degree_level"] == "bachelor"
    assert a["experience_years"] == 7
    assert a["seniority"] == "senior"
    assert a["experience"][0]["start"] == "2021-09" and a["experience"][0]["end"] == "present"
    assert a["target_roles"][0] == "Frontend Developer"
    assert {"React", "TypeScript", "Vue.js", "Tailwind CSS", "CSS", "HTML"} <= set(a["top_skills"])
    # spelling variants are merged, not listed twice
    assert "Css3" not in a["top_skills"] and "Html5" not in a["top_skills"]
    assert a["languages"] == {"French": "Native", "English": "Fluent", "Arabic": "Intermediate"}
    assert "Remote" in a["target_locations"]  # "télétravail"


def test_cv_without_section_headings():
    a = parse_cv(DATA_CV_NO_SECTIONS, TECH_TAXONOMY, today=TODAY)
    assert a["name"] == "Lena Fischer"
    assert a["location"] == "Berlin, Germany"
    assert "Data Engineer" in a["target_roles"]
    assert {"Spark", "Airflow", "dbt", "BigQuery"} <= set(a["top_skills"])


def test_role_classifier_uses_skills_not_a_fixed_list():
    data = predict_roles({"sql": 1, "airflow": 1.5, "spark": 1.5, "etl": 1, "dbt": 1})
    web = predict_roles({"react": 1.5, "typescript": 1.2, "css": 1, "html": 1, "next.js": 1})
    assert data[0][0] == "Data Engineer"
    assert web[0][0] == "Frontend Developer"


def test_empty_text():
    a = analyze_cv_content("")
    assert a["top_skills"] == [] and a["target_roles"] == []


def _make_docx(path, lines):
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>' for line in lines)
    doc = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)


def test_docx_and_txt_extraction(tmp_path):
    _make_docx(tmp_path / "cv.docx", FRONTEND_FR_CV.strip().splitlines())
    assert extract_cv_text(tmp_path / "cv.docx").splitlines()[0] == "Karim Benali"
    (tmp_path / "cv.txt").write_text(BACKEND_CV, encoding="utf-8")
    assert "Yasmine" in extract_cv_text(tmp_path / "cv.txt")
    (tmp_path / "cv.exe").write_bytes(b"MZ\x00\x00")
    assert extract_cv_text(tmp_path / "cv.exe") == ""


def test_pdf_extraction_reads_text_not_bytes(tmp_path):
    pytest.importorskip("pypdf")
    from src.candidate.cv_generator import generate_resume_pdf
    pdf = generate_resume_pdf({"name": "Lena Fischer", "headline": "Data Engineer", "core_stack": ["Python", "Spark"],
                               "target_titles": ["Data Engineer"]})
    (tmp_path / "cv.pdf").write_bytes(pdf)
    text = extract_cv_text(tmp_path / "cv.pdf")
    assert "Lena Fischer" in text and "%PDF" not in text


# --- profile mapping --------------------------------------------------------------------------

def test_upload_fills_only_empty_fields():
    a = parse_cv(BACKEND_CV, TECH_TAXONOMY, today=TODAY)
    current = {"name": "Yasmine E.", "headline": "My own headline", "core_stack": [], "experience_years": 0,
               "degree_level": "bachelor", "target_experience_level": "entry", "languages": {}}
    u = profile_updates_from_cv(a, current, overwrite=False)
    assert "name" not in u and "headline" not in u  # user-entered values are kept
    assert u["core_stack"][0] == "Python"
    assert u["experience_years"] == 4
    assert u["degree_level"] == "master" and u["target_experience_level"] == "mid"  # defaults count as empty
    assert u["languages"]["Arabic"] == "Native"


def test_sync_overwrites():
    a = parse_cv(BACKEND_CV, TECH_TAXONOMY, today=TODAY)
    u = profile_updates_from_cv(a, {"name": "Old", "headline": "Old"}, overwrite=True)
    assert u["name"] == "Yasmine El Idrissi" and u["headline"] == "Backend Software Engineer (Python)"


# --- upload endpoint rules --------------------------------------------------------------------

@pytest.fixture
def user_id():
    from src.storage.db import get_session, init_db
    from src.storage.models import User
    init_db()
    with get_session() as s:
        u = User(email=f"cv_{secrets.token_hex(5)}@example.com", full_name="CV Tester", role="user", is_active=True)
        s.add(u)
        s.commit()
        return u.id


def test_upload_rejects_unsupported_or_fake_files(user_id, monkeypatch, tmp_path):
    from src.candidate.profile_manager import save_user_uploaded_cv
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        save_user_uploaded_cv(user_id, b"MZ\x90\x00", "cv.exe")
    with pytest.raises(ValueError):
        save_user_uploaded_cv(user_id, b"not a pdf", "cv.pdf")


def test_upload_docx_keeps_extension_and_fills_profile(user_id, monkeypatch, tmp_path):
    from src.candidate.profile_manager import save_user_uploaded_cv
    monkeypatch.chdir(tmp_path)
    _make_docx(tmp_path / "src.docx", FRONTEND_FR_CV.strip().splitlines())
    res = save_user_uploaded_cv(user_id, (tmp_path / "src.docx").read_bytes(), "Karim CV.docx")
    assert res["filename"].endswith(".docx")
    assert (tmp_path / "uploads" / "resumes" / f"user_{user_id}" / res["filename"]).is_file()
    assert res["resume_path"] is None  # a PDF is generated from the profile for attachments
    profile = res["profile"]
    assert profile["resume_text"].startswith("Karim Benali")
    assert "React" in profile["core_stack"]
    assert profile["target_titles"][0] == "Frontend Developer"
