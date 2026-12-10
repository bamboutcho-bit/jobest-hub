"""Professional application router: explicit recruiter email first, public ATS second."""
from __future__ import annotations

import json
import logging
import re
import smtplib
from typing import Any
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from config.settings import settings
from src.application.web_apply import apply_via_browser, detect_ats, is_board_url
from src.evaluation.language import is_french_job
from src.outreach.safety import (
    clean_email,
    has_unresolved_placeholders,
    is_inverted_perspective,
    normalize_email,
    validate_external_email,
    validate_message_content,
)
from src.storage.outbound import claim_outbound, mark_failed, mark_sent, mark_unknown
from src.storage.quota import reserve_outbound_send

logger = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"\b[a-zA-Z0-9][a-zA-Z0-9._%+-]*@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
GENERIC_LOCAL_SCORES = {
    "recruiter": 45, "recruiting": 45, "talent": 40, "hiring": 38,
    "hr": 32, "jobs": 30, "careers": 28, "apply": 34, "applications": 34,
    "people": 18, "contact": 8,
}
GENERIC_BAD = {
    "noreply", "no-reply", "donotreply", "do-not-reply", "notifications",
    "mailer-daemon", "daemon", "postmaster", "abuse", "privacy", "data.privacy",
    "dataprivacy", "dpo", "gdpr", "legal", "security", "accommodation",
    "_accommodation", "accessibility", "compliance", "copyright", "dmca",
}
PERSONAL_DOMAINS = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com", "gmx.com"}


_PLACEHOLDER_NAMES = ("candidate", "python ai architect", "ss", "applicant", "unknown")


def _clean_sender_name(profile: dict | None = None) -> str:
    """The candidate's own name. Never another user's: no global profile lookup, no hard-coded person.

    The operator's SENDER_DISPLAY_NAME is only used when there is no candidate profile at all.
    """
    name = ((profile or {}).get("name") or "").strip()
    if name.lower() in _PLACEHOLDER_NAMES:
        name = ""
    if not name and not profile:
        name = (getattr(settings, "sender_display_name", "") or "").strip()
    if " - " in name:
        name = name.split(" - ")[0].strip()
    elif " — " in name:
        name = name.split(" — ")[0].strip()
    return name



def sanitize_application_text(text: str, sender: str, company: str, title: str, is_french: bool) -> str:
    if not text:
        return ""
    result = text
    recruiter_greeting = "l'équipe recrutement" if is_french else "Hiring Team"

    # 1. Replace greeting placeholders like "Bonjour [Nom]," or "Dear [Name],"
    result = re.sub(r"(Bonjour|Cher|Chère)\s+\[(?:Nom|Nom du recruteur|Prénom|Recruiter Name|Recruiter)\]", rf"\1 {recruiter_greeting}", result, flags=re.I)
    result = re.sub(r"(Dear|Hello|Hi)\s+\[(?:Name|Recruiter Name|Hiring Manager|Recruiter)\]", rf"\1 {recruiter_greeting}", result, flags=re.I)
    result = re.sub(r"\[(?:Nom|Nom du recruteur|Prénom|Recruiter Name|Recruiter|Hiring Manager)\]", recruiter_greeting, result, flags=re.I)

    # 2. Replace company placeholders
    comp_sub = company or ("l'entreprise" if is_french else "your team")
    result = re.sub(r"\[(?:Company|Entreprise|Nom de l'entreprise|Company Name|insert company[^\]]*)\]", comp_sub, result, flags=re.I)

    # 3. Replace title placeholders
    tit_sub = title or ("Poste" if is_french else "Position")
    result = re.sub(r"\[(?:Role|Poste|Titre du poste|Job Title|Titre|insert role[^\]]*)\]", tit_sub, result, flags=re.I)

    # 4. Replace candidate placeholders
    result = re.sub(r"\[(?:Candidate Name|Votre Nom|Nom du candidat|Candidate)\]", sender, result, flags=re.I)
    result = re.sub(r"\bCandidate Name\b", sender, result, flags=re.I)

    # 5. Remove any remaining bracketed placeholders like [City], [Skill], etc.
    result = re.sub(r"\[[A-Za-z0-9\s_/\-–—]+\]", "", result)

    # 6. Normalize spacing
    result = re.sub(r"[ \t]+", " ", result)
    result = re.sub(r" ,", ",", result)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def _default_french_application(company: str, title: str, sender: str, profile: dict | None = None) -> str:
    from src.candidate.letter_text import application_email
    return application_email(company or "l'entreprise", title or "ce poste", sender, profile, french=True, letter_attached=True)


def _default_english_application(company: str, title: str, sender: str, profile: dict | None = None) -> str:
    from src.candidate.letter_text import application_email
    return application_email(company or "your team", title or "this position", sender, profile, letter_attached=True)


def _get_job_val(job: Any, key: str, default: Any = None) -> Any:
    if job is None:
        return default
    if isinstance(job, dict):
        return job.get(key, default)
    return getattr(job, key, default)


def _application_subject(job: Any, profile: dict | None = None) -> str:
    is_fr = is_french_job(job)
    sender = _clean_sender_name(profile)
    title = (_get_job_val(job, "title") or ("Poste" if is_fr else "Position")).strip()
    company = (_get_job_val(job, "company") or "").strip()

    if is_fr:
        default_subj = f"Candidature — {title} — {sender}"
        custom = _get_job_val(job, "application_subject_fr") or _get_job_val(job, "application_subject")
        if custom and isinstance(custom, str):
            sanitized = sanitize_application_text(custom, sender, company, title, is_french=True)
            for bad in ("Python AI Architect", "Candidate Name", "Candidate", "ss"):
                sanitized = re.sub(rf"\s*[-—–]\s*{re.escape(bad)}.*$", "", sanitized, flags=re.I)
                sanitized = re.sub(rf"\b{re.escape(bad)}\b", sender, sanitized, flags=re.I)
            if sanitized.lower().startswith("application"):
                sanitized = re.sub(r"^Application\b", "Candidature", sanitized, flags=re.I)
            if not has_unresolved_placeholders(sanitized) and not is_inverted_perspective(sanitized) and len(sanitized) >= 10:
                if any(fr in sanitized.lower() for fr in ("candidature", "poste", "développeur", "developpeur", "ingénieur", "ingenieur")):
                    if sender.lower() not in sanitized.lower():
                        sanitized = f"{sanitized} — {sender}"
                    return sanitized
        return default_subj
    else:
        default_subj = f"Application — {title} — {sender}"
        custom = _get_job_val(job, "application_subject") or _get_job_val(job, "application_subject_fr")
        if custom and isinstance(custom, str):
            sanitized = sanitize_application_text(custom, sender, company, title, is_french=False)
            for bad in ("Python AI Architect", "Candidate Name", "Candidate", "ss"):
                sanitized = re.sub(rf"\s*[-—–]\s*{re.escape(bad)}.*$", "", sanitized, flags=re.I)
                sanitized = re.sub(rf"\b{re.escape(bad)}\b", sender, sanitized, flags=re.I)
            if sanitized.lower().startswith("candidature"):
                sanitized = re.sub(r"^Candidature\b", "Application", sanitized, flags=re.I)
            if not has_unresolved_placeholders(sanitized) and not is_inverted_perspective(sanitized) and len(sanitized) >= 10:
                if sender.lower() not in sanitized.lower():
                    sanitized = f"{sanitized} — {sender}"
                return sanitized
        return default_subj


def _application_body(job: Any, profile: dict | None = None) -> str:
    is_fr = is_french_job(job)
    sender = _clean_sender_name(profile)
    company = (_get_job_val(job, "company") or "").strip()
    title = (_get_job_val(job, "title") or "").strip()

    if is_fr:
        candidates = [
            _get_job_val(job, "application_email_fr"),
            _get_job_val(job, "application_email_body"),
            _get_job_val(job, "recruiter_pitch_fr"),
        ]
        default_body = _default_french_application(company, title, sender, profile=profile)
    else:
        candidates = [
            _get_job_val(job, "application_email_en"),
            _get_job_val(job, "application_email_body"),
            _get_job_val(job, "recruiter_pitch_en"),
        ]
        default_body = _default_english_application(company, title, sender, profile=profile)


    for cand in candidates:
        if not cand or not isinstance(cand, str):
            continue
        text = cand.strip()
        if len(text) < 40:
            continue
        # Immediately discard if it has employer/recruiter tone
        if is_inverted_perspective(text):
            continue

        sanitized = sanitize_application_text(text, sender, company, title, is_french=is_fr)
        if has_unresolved_placeholders(sanitized):
            continue
        if is_inverted_perspective(sanitized):
            continue
        if len(sanitized) < 40:
            continue

        # Language matching check
        if is_fr:
            if any(sanitized.lower().startswith(en_start) for en_start in ("dear ", "hello ", "hi ", "i am ", "i'm ")):
                continue
            if not any(w in sanitized.lower() for w in ("bonjour", "madame", "monsieur", "candidature", "cordialement", "je me permets", "mon cv", "votre offre", "remerciant")):
                continue
        else:
            if any(sanitized.lower().startswith(fr_start) for fr_start in ("bonjour", "madame", "monsieur", "cher", "chère")):
                continue
            if not any(w in sanitized.lower() for w in ("dear", "hello", "hi", "application", "regards", "sincerely", "writing to submit", "resume")):
                continue

        # Strip any existing signoff with dummy/test names
        for bad_name in ("Python AI Architect", "Candidate Name", "Candidate", "ss"):
            sanitized = re.sub(rf"(?:Best regards|Sincerely|Bien cordialement|Cordialement),?\s*\n+{re.escape(bad_name)}.*$", "", sanitized, flags=re.IGNORECASE | re.DOTALL).strip()
            sanitized = re.sub(rf"\b{re.escape(bad_name)}\b", sender, sanitized, flags=re.IGNORECASE)

        # Ensure applicant signature is present (single clean signature)
        if sender.lower() not in sanitized.lower():
            closing = "\n\nBien cordialement,\n" if is_fr else "\n\nBest regards,\n"
            sanitized = f"{sanitized}{closing}{sender}"
        return sanitized

    return default_body


def _normalize_emails(values) -> list[str]:
    if not values:
        return []
    if isinstance(values, str):
        try:
            parsed = json.loads(values)
            values = parsed if isinstance(parsed, list) else [values]
        except Exception:
            values = [values]
    if not isinstance(values, (list, tuple, set)):
        values = [values]
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        for addr in EMAIL_RE.findall(str(value or "")):
            key = clean_email(addr)
            if key and key not in seen:
                seen.add(key)
                result.append(key)
    return result


def extract_application_emails(raw_description: str, emails=None) -> list[str]:
    candidates = _normalize_emails(emails) + _normalize_emails(EMAIL_RE.findall(str(raw_description or "")))
    out, seen = [], set()
    for addr in candidates:
        cleaned = clean_email(addr)
        if not cleaned or cleaned in seen:
            continue
        safety_check = validate_external_email(cleaned, allow_personal_domain=True, check_mx=False)
        if not safety_check.allowed:
            continue
        seen.add(cleaned)
        out.append(cleaned)
    return out


def rank_application_emails(emails: list[str], raw_description: str = "", company_url: str | None = None) -> list[str]:
    text = str(raw_description or "").lower()
    company_host = (urlparse(company_url).hostname or "").lower().removeprefix("www.") if company_url else ""
    scored = []
    for email_addr in emails:
        local, domain = email_addr.split("@", 1)
        score = 0
        for token, points in GENERIC_LOCAL_SCORES.items():
            if token in local:
                score += points
        if domain and company_host and (domain == company_host or domain.endswith("." + company_host) or company_host.endswith("." + domain)):
            score += 25
        context = text[:2000]
        if local in context and any(k in context for k in ("apply", "application", "recruiter", "recruitment", "hiring", "cv", "resume")):
            score += 25
        if domain in PERSONAL_DOMAINS:
            score -= 20
        scored.append((score, email_addr))
    return [email for _, email in sorted(scored, key=lambda x: (-x[0], x[1]))]


def _discover_public_contact_emails(job: dict) -> list[str]:
    """Find hiring/contact mailboxes only on pages already associated with the posting."""
    seed_urls = []
    for value in (job.get("company_url"), job.get("application_url"), job.get("job_url")):
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            seed_urls.append(value)
    if not seed_urls:
        return []

    queue: list[str] = []
    seen_urls: set[str] = set()
    for base in seed_urls[:3]:
        if base not in seen_urls:
            queue.append(base); seen_urls.add(base)
        try:
            parsed = urlparse(base)
            if parsed.hostname and not is_board_url(base):
                for suffix in ("/careers", "/jobs", "/contact", "/about/careers"):
                    candidate = f"{parsed.scheme}://{parsed.netloc}{suffix}"
                    if candidate not in seen_urls:
                        queue.append(candidate); seen_urls.add(candidate)
        except Exception:
            continue

    found: list[str] = []
    seen_emails: set[str] = set()
    allowed_hosts = set()
    for seed in seed_urls[:3]:
        host = (urlparse(seed).hostname or "").lower().removeprefix("www.")
        if host and not is_board_url(seed):
            allowed_hosts.add(host)

    for url in queue[:3]:
        try:
            response = requests.get(url, headers={"User-Agent": "Mozilla/5.0 JobSearchAutomation/2.0"}, timeout=3, allow_redirects=True)
            if response.status_code >= 400 or "text/html" not in response.headers.get("content-type", "text/html").lower():
                continue
            content = response.text[:500_000]
            parsed = urlparse(response.url)
            response_host = (parsed.hostname or "").lower().removeprefix("www.")
            if allowed_hosts and not any(response_host == h or response_host.endswith("." + h) or h.endswith("." + response_host) for h in allowed_hosts):
                continue
            for addr in EMAIL_RE.findall(content):
                addr = normalize_email(addr)
                if not addr or addr in seen_emails:
                    continue
                safety_check = validate_external_email(addr, allow_personal_domain=False, check_mx=True)
                if not safety_check.allowed:
                    continue
                local = addr.split("@", 1)[0]
                # Only keep addresses that look like professional/hiring mailboxes here.
                if local not in GENERIC_LOCAL_SCORES and not any(t in local for t in ("recruit", "talent", "hiring", "career", "hr", "job")):
                    continue
                seen_emails.add(addr); found.append(addr)
        except Exception:
            continue

    if not found and not job.get("_hr_enrichment_attempted") and getattr(settings, "enable_hr_enrichment", True) and (job.get("company") or job.get("company_url")):
        try:
            from src.ingestion.hr_enrichment import discover_hr_contacts_for_company
            hr_contacts = discover_hr_contacts_for_company(
                company_name=job.get("company", ""),
                company_url=job.get("company_url"),
                job_url=job.get("job_url"),
            )
            for c in hr_contacts:
                if c.confidence >= 65 and c.email not in seen_emails:
                    seen_emails.add(c.email)
                    found.append(c.email)
        except Exception as err:
            logger.debug("HR discovery fallback skipped: %s", err)

    return found


def _save_eml_draft(msg: EmailMessage, job_id, company, title) -> str | None:
    try:
        directory = Path(settings.candidate_resume_path).parent.parent / "outreach_drafts"
        directory.mkdir(parents=True, exist_ok=True)
        safe_company = re.sub(r"[^A-Za-z0-9]+", "_", str(company or "company"))[:35].strip("_")
        safe_title = re.sub(r"[^A-Za-z0-9]+", "_", str(title or "job"))[:45].strip("_")
        path = directory / f"application_{job_id or 'new'}_{safe_company}_{safe_title}.eml"
        path.write_bytes(bytes(msg))
        return str(path)
    except Exception:
        logger.exception("Could not write application draft")
        return None


def _attach_documents(msg: EmailMessage, profile: dict | None = None, user_id: int | None = None, job: Any = None) -> bool:
    from src.candidate.profile_manager import resolve_user_resume_path
    resume_target = resolve_user_resume_path(user_id=user_id, profile=profile, auto_generate=True)
    has_resume = False
    
    sender_name = _clean_sender_name(profile).replace(" ", "_")
    if resume_target and resume_target.is_file():
        filename = f"{sender_name}_CV.pdf" if resume_target.name.lower() in ("resume.pdf", "cv.pdf", "placeholder.pdf") else (f"{sender_name}_CV.pdf" if not resume_target.name.endswith(".pdf") else resume_target.name)
        msg.add_attachment(resume_target.read_bytes(), maintype="application", subtype="pdf", filename=filename)
        has_resume = True

    # Dedicated company motivation letter generated as .docx
    if job:
        try:
            from src.candidate.cover_letter_generator import generate_cover_letter_docx
            from src.evaluation.language import is_french_job
            is_fr = is_french_job(job)
            company_raw = (_get_job_val(job, "company") or "Company").strip()
            safe_company = re.sub(r"[^A-Za-z0-9_-]", "_", company_raw)[:30].strip("_") or "Company"
            prefix = "Lettre_Motivation" if is_fr else "Motivation_Letter"
            docx_filename = f"{sender_name}_{prefix}_{safe_company}.docx"

            letter_docx = generate_cover_letter_docx(job, profile=profile, is_french=is_fr)
            if letter_docx:
                msg.add_attachment(
                    letter_docx,
                    maintype="application",
                    subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=docx_filename
                )
                logger.info("Attached dedicated company motivation letter (.docx) for %s: %s", company_raw, docx_filename)
        except Exception as err:
            logger.warning("Could not attach company motivation letter docx: %s", err)

    return has_resume


def _build_application_message(
    to_addr: str,
    subject: str,
    body: str,
    profile: dict | None = None,
    user_id: int | None = None,
    job: Any = None,
) -> tuple[EmailMessage, bool]:
    msg = EmailMessage()
    msg["Message-ID"] = make_msgid()
    msg["Subject"] = subject
    from_name = _clean_sender_name(profile)
    user_cfg = {}
    try:
        from src.storage.user_settings import get_user_effective_settings
        uid = user_id or (profile.get("user_id") if profile else None)
        user_cfg = get_user_effective_settings(user_id=uid)
    except Exception:
        pass
    from_email = (profile.get("email") if profile else None) or user_cfg.get("sender_email") or settings.sender_email
    msg["From"] = f"{from_name} <{from_email}>"
    msg["To"] = to_addr
    msg["Reply-To"] = from_email
    msg.set_content(body)
    return msg, _attach_documents(msg, profile=profile, user_id=user_id, job=job)



def _send_email(msg: EmailMessage, to_addr: str, session, *, job_id: int | None, idempotency_key: str, allow_personal_domain: bool = False, user_id: int | None = None) -> tuple[bool, str | None]:
    if getattr(settings, "outbound_send_kill_switch", False):
        return False, "Outbound email sending is disabled or kill-switched."

    user_cfg = {}
    try:
        from src.storage.user_settings import get_user_effective_settings
        user_cfg = get_user_effective_settings(user_id=user_id)
    except Exception:
        pass

    user_pass = user_cfg.get("smtp_password")
    if user_pass:
        s_email = user_cfg.get("sender_email") or settings.sender_email
        s_host = user_cfg.get("smtp_host") or settings.sender_smtp_host
        s_port = user_cfg.get("smtp_port") or settings.sender_smtp_port
        s_pass = user_pass
    else:
        s_email = settings.sender_email
        s_host = settings.sender_smtp_host
        s_port = settings.sender_smtp_port
        s_pass = settings.sender_smtp_password

    if not all([s_email, s_host, s_pass]):
        return False, "Sender SMTP configuration is incomplete."
    recipient_check = validate_external_email(to_addr, allow_personal_domain=allow_personal_domain)
    if not recipient_check.allowed:
        return False, recipient_check.reason
    body = msg.get_body(preferencelist=("plain",))
    body_text = body.get_content() if body else ""
    content_check = validate_message_content(msg.get("Subject", ""), body_text)
    if not content_check.allowed:
        return False, content_check.reason

    try:
        ledger = claim_outbound(session, idempotency_key=idempotency_key, job_id=job_id, email_type="application", recipient=to_addr, subject=msg.get("Subject", ""), message_id=msg.get("Message-ID", ""))
        reserve_outbound_send(session, email_type="application")
    except RuntimeError as exc:
        try:
            mark_failed(session, ledger, str(exc))
        except Exception:
            pass
        return False, str(exc)

    try:
        with smtplib.SMTP(s_host, s_port, timeout=30) as server:
            server.ehlo(); server.starttls(); server.ehlo(); server.login(s_email, s_pass); server.send_message(msg)
        mark_sent(session, ledger)
        return True, None
    except Exception as exc:
        mark_unknown(session, ledger, str(exc))
        logger.error("Application delivery state unknown for %s: %s", to_addr, exc)
        return False, f"SMTP delivery state unknown: {exc}"


def _candidate_application_url(
    raw_description: str,
    direct_url: str | None,
    source_url: str | None,
    user_id: int | None = None,
) -> str | None:
    urls = []
    for value in (direct_url, source_url):
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            urls.append(value.rstrip(".,);]>'\""))
    urls.extend(x.rstrip(".,);]>'\"") for x in re.findall(r"https?://[^\s<>\"']+", str(raw_description or "")))
    # 1. Prefer direct non-board application URLs (direct employer / ATS)
    for url in urls:
        if not is_board_url(url):
            return url

    # Resolve per-user effective settings for web and portal auto-apply
    user_cfg = {}
    if user_id:
        try:
            from src.storage.user_settings import get_user_effective_settings
            user_cfg = get_user_effective_settings(user_id=user_id)
        except Exception:
            pass

    # LinkedIn / Indeed pages are only used when the server allows browser applying and the person switched that site on
    web_enabled = bool(getattr(settings, "auto_apply_web_enabled", False))
    linkedin_enabled = user_cfg.get("auto_apply_linkedin_enabled") if "auto_apply_linkedin_enabled" in user_cfg else getattr(settings, "auto_apply_linkedin_enabled", False)
    indeed_enabled = user_cfg.get("auto_apply_indeed_enabled") if "auto_apply_indeed_enabled" in user_cfg else getattr(settings, "auto_apply_indeed_enabled", True)

    # 2. If web automation is enabled, allow LinkedIn and Indeed portals
    if web_enabled:
        for url in urls:
            host = (urlparse(url).hostname or "").lower().removeprefix("www.")
            if "linkedin.com" in host and linkedin_enabled:
                return url
            if "indeed.com" in host and indeed_enabled:
                return url

    return None


def browser_apply_allowed(url: str, user_cfg: dict) -> bool:
    """May the browser fill in this application form for this person?

    The installation must allow it (AUTO_APPLY_WEB_ENABLED) and the person must have switched on that kind of site:
    LinkedIn, Indeed, or company websites. All three are off until they choose them in Settings / setup.
    """
    if not _as_bool(getattr(settings, "auto_apply_web_enabled", False)):
        return False
    host = (urlparse(url or "").hostname or "").lower().removeprefix("www.")
    if "linkedin.com" in host:
        return _as_bool(user_cfg.get("auto_apply_linkedin_enabled"))
    if "indeed." in host:
        return _as_bool(user_cfg.get("auto_apply_indeed_enabled"))
    if is_board_url(url):
        return False
    return _as_bool(user_cfg.get("auto_apply_web_enabled"))


def _as_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def job_place_fields(job_record: dict, session=None) -> dict:
    """Location, remote flag and searched place of a job, from the record or the database."""
    fields = {k: job_record.get(k) for k in ("location", "is_remote", "search_location")}
    job_id = job_record.get("id")
    if job_id and session is not None and any(fields[k] is None for k in fields):
        try:
            from src.storage.models import JobPosting
            row = session.get(JobPosting, job_id)
            if row is not None:
                for k in fields:
                    if fields[k] is None:
                        fields[k] = getattr(row, k, None)
        except Exception:
            pass
    return fields


def outside_chosen_places(job_record: dict, profile: dict | None, session=None) -> str | None:
    """Why this job is outside the person's chosen countries/cities, or None if it's inside (or no choice)."""
    from src.evaluation.location_gate import job_in_chosen_places
    fields = job_place_fields(job_record, session)
    if fields.get("location") is None and not fields.get("search_location") and fields.get("is_remote") is None:
        return None  # a record with no place information at all (stored jobs always have one): nothing to check
    ok, why = job_in_chosen_places(fields, profile)
    return None if ok else why


def apply_to_job(job_record: dict, session=None, profile: dict | None = None, *, manual: bool = False) -> dict:
    """Apply to one job. Automatic applications (manual=False) are only made to jobs in the places the
    person currently chose to work; a job the person sends themselves (manual=True) is not restricted."""
    uid = job_record.get("user_id")
    u_cfg = {}
    if uid:
        try:
            from src.storage.user_settings import get_user_effective_settings
            u_cfg = get_user_effective_settings(user_id=uid)
        except Exception:
            u_cfg = {}

    apply_mode = u_cfg.get("auto_apply_mode") or getattr(settings, "auto_apply_mode", "send")
    has_smtp = bool(u_cfg.get("smtp_password") or getattr(settings, "sender_smtp_password", None))
    outbound_send_enabled = u_cfg.get("outbound_send_enabled") if "outbound_send_enabled" in u_cfg else (
        getattr(settings, "outbound_send_enabled", False) or (apply_mode == "send" and has_smtp)
    )

    if profile is None:
        try:
            from src.candidate.profile_manager import get_active_profile
            profile = get_active_profile(user_id=uid, session=session)
        except Exception:
            profile = None

    job_id = job_record.get("id")
    if job_id and session:
        from src.storage.models import JobPosting, PipelineStage
        existing_job = session.get(JobPosting, job_id)
        if existing_job and (existing_job.pipeline_stage == PipelineStage.APPLIED or existing_job.applied_at is not None):
            logger.info("Job %s was already applied to on %s — skipping duplicate application send.", job_id, existing_job.applied_at)
            return {
                "application_method": existing_job.application_method or "recruiter_email",
                "application_email": existing_job.application_email,
                "application_url": existing_job.application_url,
                "application_status": existing_job.application_status or "sent",
                "application_error": None,
                "resume_attached": bool(existing_job.resume_attached),
                "applied": True,
                "applied_at": existing_job.applied_at,
                "thread_subject": existing_job.thread_subject,
                "already_applied": True,
            }

    if not manual:
        why = outside_chosen_places(job_record, profile, session)
        if why:
            logger.info("Job %s not applied automatically: %s", job_id, why)
            return {"application_method": "n/a", "application_email": None,
                    "application_url": job_record.get("application_url") or job_record.get("job_url"),
                    "application_status": "held_location", "application_error": why,
                    "resume_attached": False, "applied": False, "thread_subject": None, "message_id": None}

    raw_description = job_record.get("raw_description") or ""
    explicit_emails = _normalize_emails(job_record.get("application_emails"))
    emails = extract_application_emails(raw_description, explicit_emails)
    discovered = False
    if not emails:
        emails = extract_application_emails(raw_description, _discover_public_contact_emails(job_record))
        discovered = bool(emails)
    ranked = rank_application_emails(emails, raw_description, job_record.get("company_url"))
    app_email = clean_email(ranked[0]) if ranked else None
    app_url = _candidate_application_url(
        raw_description,
        job_record.get("application_url"),
        job_record.get("job_url"),
        user_id=uid,
    )

    if ranked:
        primary_email = clean_email(ranked[0])
        if not primary_email:
            return {"application_method": "recruiter_email", "application_email": None, "application_url": app_url, "application_status": "invalid_recipient", "application_error": f"Invalid email format: {ranked[0]}", "resume_attached": False, "applied": False, "thread_subject": None, "message_id": None}
        body = _application_body(job_record, profile=profile)
        subject = _application_subject(job_record, profile=profile)
        if not body:
            return {"application_method": "recruiter_email", "application_email": primary_email, "application_url": app_url, "application_status": "content_missing", "application_error": "No generated application message was available.", "resume_attached": False, "applied": False, "thread_subject": subject, "message_id": None}
        
        # Save a single draft
        msg, resume_attached = _build_application_message(
            primary_email,
            subject,
            body,
            profile=profile,
            user_id=uid,
            job=job_record,
        )
        draft_path = _save_eml_draft(msg, job_record.get("id"), job_record.get("company"), job_record.get("title"))
        
        if apply_mode == "send" and outbound_send_enabled and not resume_attached and not settings.auto_apply_allow_missing_resume:
            resume_display_path = (profile.get("resume_path") if profile else None) or settings.candidate_resume_path
            return {"application_method": "recruiter_email", "application_email": primary_email, "application_url": app_url, "application_status": "resume_missing", "application_error": f"Resume not found at {resume_display_path}", "resume_attached": False, "draft_path": draft_path, "applied": False, "thread_subject": subject, "message_id": None}
        
        if apply_mode == "send" and session is not None and outbound_send_enabled:
            allow_personal = primary_email in explicit_emails and settings.allow_personal_application_recipient_domains
            idempotency_key = f"application:{job_record.get('id')}:{primary_email}:{job_record.get('title')}"
            sent, error = _send_email(msg, primary_email, session, job_id=job_record.get("id"), idempotency_key=idempotency_key, allow_personal_domain=allow_personal, user_id=uid)
            
            return {
                "application_method": "recruiter_email" if sent else "recruiter_email_blocked",
                "application_email": primary_email,
                "application_url": app_url,
                "application_status": "sent" if sent else "blocked",
                "application_error": error if not sent else None,
                "resume_attached": resume_attached,
                "draft_path": draft_path,
                "applied": sent,
                "thread_subject": subject,
                "message_id": msg.get("Message-ID") if sent else None,
                "applied_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc) if sent else None,
                "application_body": body,
            }
        draft_reason = "SMTP credentials not configured in Settings — application saved as draft ready to send" if not has_smtp else "Auto-apply mode set to draft"
        return {"application_method": "recruiter_email_draft", "application_email": primary_email, "application_url": app_url, "application_status": "draft", "application_error": draft_reason, "resume_attached": resume_attached, "draft_path": draft_path, "applied": False, "thread_subject": subject, "application_body": body, "message_id": None}

    if session is not None and app_url and apply_mode == "send" and browser_apply_allowed(app_url, u_cfg):
        body = _application_body(job_record, profile=profile)
        subject = _application_subject(job_record, profile=profile)
        result = apply_via_browser({**job_record, "application_url": app_url, "application_body": body, "application_subject": subject}, session, profile=profile)
        result.setdefault("application_email", None); result.setdefault("thread_subject", None); result.setdefault("message_id", None)
        from src.candidate.profile_manager import resolve_user_resume_path
        has_resume = bool(resolve_user_resume_path(user_id=uid, profile=profile, auto_generate=True))
        result.setdefault("resume_attached", has_resume)
        return result


    listing_url = job_record.get("job_url")
    if listing_url and is_board_url(listing_url):
        host = (urlparse(listing_url).hostname or "").lower()
        status = "manual_linkedin" if "linkedin.com" in host else "manual_job_board"
        method = "linkedin_manual" if "linkedin.com" in host else "job_board_manual"
        return {"application_method": method, "application_email": None, "application_url": listing_url, "application_status": status, "applied": False, "thread_subject": None, "message_id": None}
    if app_url:
        return {"application_method": "manual_portal", "application_email": None, "application_url": app_url, "application_status": "manual_portal", "applied": False, "thread_subject": None, "message_id": None}
    return {"application_method": "no_application_channel", "application_email": None, "application_url": None, "application_status": "no_application_channel", "applied": False, "thread_subject": None, "message_id": None}
