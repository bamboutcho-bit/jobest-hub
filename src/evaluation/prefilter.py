"""Cheap deterministic relevance gate; sponsorship is never a hard discovery gate."""
from __future__ import annotations

import re
from typing import Any
import requests
try:
    import numpy as np
except ImportError:
    np = None

from config.settings import settings


def _keywords() -> list[str]:
    return [x.strip().lower() for x in settings.visa_signal_keywords.split(",") if x.strip()]


_embedding_available: bool | None = None
_profile_embeddings: dict[str, Any] = {}  # per profile text, so each user is ranked against their own profile


def _get_embedding(text: str, model: str = "nomic-embed-text") -> Any:
    global _embedding_available
    if np is None or _embedding_available is False:
        return None

    base_url = (settings.ollama_base_url or "http://ollama:11434").rstrip("/")
    url = f"{base_url}/api/embeddings"
    payload = {"model": model, "prompt": text}
    try:
        response = requests.post(url, json=payload, timeout=2)
        if response.status_code == 200:
            _embedding_available = True
            return np.array(response.json()["embedding"])
        _embedding_available = False
    except Exception:
        _embedding_available = False
    return None


def _cosine_similarity(a: Any, b: Any) -> float:
    if np is None:
        return 0.0
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if norm == 0:
        return 0.0
    return float(np.dot(a, b) / norm)


def _profile_text(profile: dict) -> str:
    return " ".join(str(x) for key in ("target_titles", "core_stack", "keywords") for x in (profile.get(key) or []))


def _get_profile_embedding(profile: dict) -> Any:
    text = _profile_text(profile)
    if text not in _profile_embeddings:
        _profile_embeddings[text] = _get_embedding(text) if text.strip() else None
    return _profile_embeddings[text]


def _resolve_profile(job: dict, profile: dict | None) -> dict:
    if profile is not None:
        return profile
    from src.candidate.profile_manager import get_active_profile
    return get_active_profile(user_id=job.get("user_id")) if job.get("user_id") else {}


def relevance_score(job: dict, profile: dict | None = None) -> int:
    """How promising a job looks for THIS job's owner (their titles and skills), 0-100."""
    profile = _resolve_profile(job, profile)
    text = " ".join(str(job.get(k) or "") for k in ("title", "company", "location", "raw_description")).lower()
    title = str(job.get("title") or "").lower()
    score = 0
    title_terms = {word.lower() for t in profile.get("target_titles", []) for word in t.split() if len(word) > 2}
    score += min(40, sum(1 for word in title_terms if word in title) * 5)
    stack_terms = [str(x).lower().split()[0] for x in profile.get("core_stack", [])]
    stack_terms += [str(x).lower() for x in profile.get("keywords", [])]
    score += min(45, sum(1 for term in set(stack_terms) if term in text) * 4)
    if job.get("is_remote") or any(x in text for x in ("remote", "work from anywhere", "distributed team")):
        score += 8
    hard_penalties = [str(x).lower() for x in profile.get("negative_keywords", [])]
    if any(term in title or term in text[:2000] for term in hard_penalties if term):
        score -= 35
    
    final_score = score
    
    prof_emb = _get_profile_embedding(profile)
    if prof_emb is not None:
        # Embed the job text (first 3000 chars to avoid context limits)
        job_emb = _get_embedding(text[:3000])
        if job_emb is not None:
            sim = _cosine_similarity(prof_emb, job_emb)
            # Scale similarity: map 0.55-0.80 range to 0-100 points
            semantic_score = int(max(0, min(100, (sim - 0.55) * 400)))
            
            # Use semantic score to boost the deterministic score
            final_score = max(score, semantic_score)

    return max(0, min(100, final_score))


def visa_relocation_prefilter(job: dict, profile: dict | None = None) -> tuple[bool, list[str]]:
    """Return cheap signals, but never use sponsorship language as a hard AI gate.

    Discovery is intentionally broad: a legitimate local, junior, graduate, internship,
    pre-hire or remote job may contain no visa/relocation wording at all. Ollama gets the
    final fit decision after deterministic ranking.
    """
    score = relevance_score(job, profile)
    text = " ".join(str(job.get(k) or "") for k in ("title", "company", "location", "raw_description")).lower()
    matches = [kw for kw in _keywords() if kw in text]
    if job.get("is_remote") or any(token in text for token in ("remote", "anywhere", "work from anywhere")):
        matches.append("remote_signal")
    if any(token in text for token in ("intern", "internship", "stage", "stagiaire", "graduate", "apprentice", "alternance", "pre-hire", "pre hire")):
        matches.append("early_career_signal")
    if score >= 60:
        matches.append(f"relevance_{score}")
    # Preserve the legacy optional hard prefilter only when explicitly enabled.
    # Normal operation keeps this disabled so sponsorship wording can never block
    # otherwise relevant local/remote/early-career jobs.
    if settings.claude_prefilter_enabled:
        return (score >= 50 or bool(matches)), matches
    return True, matches
