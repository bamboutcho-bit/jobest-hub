"""Application wording that fits any profession (English and French).

Built from the candidate's own headline, skills and experience: an accountant's email talks about
accounting skills, a developer's about their stack. Nothing here assumes software or a specific person.
"""
from __future__ import annotations

from typing import Any


def _skills(profile: dict[str, Any] | None, matched: list[str] | None = None, n: int = 4) -> str:
    skills = [s for s in (matched or []) if s] or [s for s in ((profile or {}).get("core_stack") or []) if s]
    return ", ".join(str(s) for s in skills[:n])


def _years(profile: dict[str, Any] | None) -> int:
    try:
        return int((profile or {}).get("experience_years") or 0)
    except (TypeError, ValueError):
        return 0


def experience_sentence(profile: dict[str, Any] | None, matched: list[str] | None = None, *, french: bool = False) -> str:
    """'As a Senior Accountant with 7 years of experience in IFRS, consolidation, tax, ...' (or the French)."""
    p = profile or {}
    headline = (p.get("headline") or "").strip()
    years = _years(p)
    skills = _skills(p, matched)
    if french:
        who = f"En tant que {headline}" if headline else "Fort(e) de mon parcours"
        yrs = f" avec {years} ans d'expérience" if years else ""
        what = f", j'ai développé une solide maîtrise de {skills}" if skills else ", j'ai développé des compétences solides"
        return f"{who}{yrs}{what}, avec le souci constant de la qualité, de la fiabilité et du résultat."
    who = f"As a {headline}" if headline else "Throughout my career"
    yrs = f" with {years} years of experience" if years else ""
    what = f", I have built strong expertise in {skills}" if skills else ", I have built strong, practical expertise"
    return f"{who}{yrs}{what}, with a constant focus on quality, reliability and results."


def pitch(company: str, title: str, name: str, profile: dict[str, Any] | None,
          matched: list[str] | None = None, *, french: bool = False) -> str:
    skills = _skills(profile, matched)
    if french:
        return (f"Bonjour l'équipe {company},\n\n"
                f"J'ai pris connaissance de votre offre pour le poste de {title}. "
                + (f"Mon expérience en {skills} correspond à ce que vous recherchez. " if skills else "")
                + f"Je serais ravi(e) d'échanger avec vous sur la manière dont je peux contribuer aux projets de {company}.\n\n"
                f"Bien cordialement,\n{name}")
    return (f"Hi {company} Team,\n\n"
            f"I saw your opening for {title} and wanted to reach out directly. "
            + (f"My experience in {skills} matches what you are looking for. " if skills else "")
            + f"I would welcome the chance to discuss how I can contribute at {company}.\n\n"
            f"Best regards,\n{name}")


def application_email(company: str, title: str, name: str, profile: dict[str, Any] | None,
                      matched: list[str] | None = None, *, french: bool = False, letter_attached: bool = False) -> str:
    location = ((profile or {}).get("current_location") or "").strip()
    if french:
        attachments = ("mon CV ainsi que ma lettre de motivation" if letter_attached else "mon CV")
        return (f"Bonjour l'équipe recrutement de {company},\n\n"
                f"Je me permets de vous soumettre ma candidature pour le poste de {title} au sein de {company}.\n\n"
                f"{experience_sentence(profile, matched, french=True)} "
                f"La lecture de votre offre confirme que mon profil correspond aux besoins de votre équipe.\n\n"
                f"Vous trouverez ci-joint {attachments}. Je reste à votre disposition pour un entretien.\n\n"
                f"En vous remerciant pour l'attention portée à ma candidature.\n\n"
                f"Bien cordialement,\n{name}" + (f"\n{location}" if location else ""))
    attachments = "my CV and a cover letter" if letter_attached else "my CV"
    return (f"Dear {company} Hiring Team,\n\n"
            f"I am writing to apply for the {title} position at {company}.\n\n"
            f"{experience_sentence(profile, matched)} "
            f"Having read the responsibilities of this role, I am confident my background fits your team's needs.\n\n"
            f"Please find attached {attachments}. I would welcome the opportunity to discuss my application in an interview.\n\n"
            f"Thank you for your time and consideration.\n\n"
            f"Sincerely,\n{name}" + (f"\n{location}" if location else ""))


def cover_letter_paragraphs(company: str, title: str, profile: dict[str, Any] | None, *, french: bool = False) -> list[str]:
    if french:
        return [
            f"Je me permets de vous adresser ma candidature pour le poste de {title} au sein de {company}. "
            f"Votre offre a retenu toute mon attention, tant par les missions proposées que par les ambitions de votre organisation.",
            experience_sentence(profile, french=True),
            f"Rejoindre {company} serait pour moi l'occasion de mettre mon énergie, mon sens de l'organisation et mon "
            f"engagement au service de vos objectifs. Autonome et rigoureux(se), je saurai être rapidement opérationnel(le).",
            f"Vous trouverez ci-joint mon CV détaillant mon parcours. Je serais heureux(se) de vous rencontrer lors d'un "
            f"entretien afin d'échanger sur l'adéquation de mon profil avec les besoins de {company}.",
        ]
    return [
        f"I am writing to apply for the {title} position at {company}. The role and your organisation's goals "
        f"caught my attention, and I would be glad to contribute to your team.",
        experience_sentence(profile),
        f"What appeals to me about {company} is the chance to take ownership and make a real impact. I work well "
        f"with others, learn quickly and care about doing things properly.",
        f"Please find my CV attached with details of my experience. I would welcome the opportunity to discuss "
        f"how I can support {company} in an interview. Thank you for your time and consideration.",
    ]
