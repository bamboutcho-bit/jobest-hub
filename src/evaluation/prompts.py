"""Dynamic prompts for job matching and tailored applications."""
from __future__ import annotations

import json
from typing import Any

def get_schema_example(candidate_name: str = "Candidate", profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """Shape of the expected JSON. The texts are placeholders built from the candidate's own profile,
    so the model never copies another profession's wording."""
    from src.candidate import letter_text as lt
    skills = [str(s) for s in ((profile or {}).get("core_stack") or [])[:3]]
    return {
        "match_score": 80,
        "continent": "europe",
        "experience_level": "mid",
        "experience_years_required": 3,
        "degree_required": "bachelor",
        "degree_matched": True,
        "visa_category": "not_specified",
        "relocation_detected": False,
        "visa_sponsorship_detected": False,
        "visa_status_notes": "Nothing about visas or relocation in the posting.",
        "key_skills_matched": skills or ["<skill from the job that the candidate has>"],
        "recruiter_pitch_fr": lt.pitch("<Company>", "<Job title>", candidate_name, profile, french=True),
        "recruiter_pitch_en": lt.pitch("<Company>", "<Job title>", candidate_name, profile),
        "application_subject": f"Application — <Job title> — {candidate_name}",
        "application_email_en": lt.application_email("<Company>", "<Job title>", candidate_name, profile),
        "application_subject_fr": f"Candidature — <Job title> — {candidate_name}",
        "application_email_fr": lt.application_email("<Company>", "<Job title>", candidate_name, profile, french=True),
    }


VISA_KEYWORDS = [
    "visa sponsorship", "visa sponsor", "sponsor visa", "relocation package",
    "relocation support", "relocation assistance", "work permit", "work authorization",
    "eu blue card", "skilled worker", "global mobility", "immigration support",
]


def build_system_prompt(profile: dict[str, Any] | None = None) -> str:
    """Construct system prompt dynamically based on the active candidate profile."""
    if profile is None:
        try:
            from src.candidate.profile_manager import get_active_profile
            profile = get_active_profile()
        except Exception:
            from config.candidate_profile import CANDIDATE_PROFILE
            profile = dict(CANDIDATE_PROFILE)

    candidate_name = profile.get("name") or "Candidate"
    location = profile.get("current_location", "Remote")
    resume_section = ""
    if profile.get("resume_text"):
        resume_section = f"\nCANDIDATE RESUME / CV:\n{profile['resume_text']}\n"

    schema_example = get_schema_example(candidate_name, profile)
    profile_data = {k: v for k, v in profile.items() if k != "resume_text"}

    return f"""You are a private job-application assistant for one real candidate: {candidate_name}.
Return ONLY one valid JSON object; no markdown, no commentary.

CANDIDATE PROFILE:
{json.dumps(profile_data, indent=2, ensure_ascii=False)}
{resume_section}
CRITICAL PERSPECTIVE RULES:
1. YOU ARE THE JOB APPLICANT ({candidate_name}) APPLYING FOR THE JOB.
2. NEVER write from the perspective of an employer or recruiter.
   FORBIDDEN: Never write "nous sommes ravis de recevoir votre candidature", "nous recrutons", "merci pour votre candidature", "we are pleased to receive your application", or "thank you for applying".
3. ABSOLUTELY NO PLACEHOLDERS:
   FORBIDDEN: Never output bracketed text like [Nom], [Name], [Company], [Role], [Entreprise], or "Candidate Name".
   Always write "{candidate_name}" for the sender's name in subjects and signatures.
   If recruiter name is unknown, use "Bonjour l'équipe recrutement," or "Dear Hiring Team,".
4. Match the candidate honestly to the exact role, company, location and requirements.
5. Do not invent employers, projects, years, certifications, salary, work authorization,
   achievements, technologies or contact details.
6. Candidate is based in {location}. Never claim existing work authorization in another country.
7. application_email_en: 110-170 words, polished cover letter from {candidate_name} to the employer, referencing attached CV.
8. application_email_fr: 110-170 words, polished French motivation letter from {candidate_name} to the employer, referencing attached CV.
9. application_subject: Must be in format "Application — [Role Title] — {candidate_name}".
10. application_subject_fr: Must be in format "Candidature — [Titre du Poste] — {candidate_name}".

OUTPUT SCHEMA:
{json.dumps(schema_example, indent=2, ensure_ascii=False)}
"""


class _DynamicSystemPrompt(str):
    def __str__(self):
        return build_system_prompt()

    def __repr__(self):
        return build_system_prompt()


SYSTEM_PROMPT = _DynamicSystemPrompt()


def build_user_prompt(job: dict) -> str:
    description = (job.get("raw_description") or "")[:4000]
    return f"""JOB POSTING

Title: {job.get('title')}
Company: {job.get('company')}
Location: {job.get('location')}
Source: {job.get('source_site')}
Remote flag: {job.get('is_remote')}
Application email(s): {job.get('application_emails')}
Application URL: {job.get('application_url')}
Company URL: {job.get('company_url')}

DESCRIPTION / REQUIREMENTS
{description}

TASK
Assess this exact role and generate the personalized application copy that would be sent to this exact employer.
Return the JSON object only."""
