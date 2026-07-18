"""
Bonus C — Live JD Parsing.
Takes raw pasted JD text (e.g. from LinkedIn) and extracts required skills,
preferred skills, and CGPA minimum using the same skill vocabulary as
extract_fields.py, plus simple heuristics for required-vs-preferred language
and slot count. No LLM call required -> deterministic, but will miss skills
phrased outside the vocabulary (documented in design_decisions.md).
"""

import re
from .extract_fields import SKILL_SYNONYMS, extract_skills


REQUIRED_MARKERS = ["required", "must have", "must-have", "mandatory", "need to know"]
PREFERRED_MARKERS = ["preferred", "nice to have", "nice-to-have", "bonus", "good to have", "plus"]


def parse_jd_text(text: str) -> dict:
    text_l = text.lower()

    # Split roughly into "required-ish" and "preferred-ish" halves by keyword position
    req_idx = min([text_l.find(m) for m in REQUIRED_MARKERS if m in text_l], default=-1)
    pref_idx = min([text_l.find(m) for m in PREFERRED_MARKERS if m in text_l], default=-1)

    if pref_idx > 0:
        required_text = text[:pref_idx]
        preferred_text = text[pref_idx:]
    else:
        required_text = text
        preferred_text = ""

    required_skills = extract_skills(required_text) or extract_skills(text)
    preferred_skills = extract_skills(preferred_text)
    # Don't double-count skills as both required and preferred
    preferred_skills = [s for s in preferred_skills if s not in required_skills]

    cgpa_min = 6.0
    m = re.search(r'(\d(?:\.\d+)?)\s*(?:cgpa|gpa)', text_l)
    if m:
        cgpa_min = float(m.group(1))

    slots = 1
    m = re.search(r'(\d+)\s*(?:slots|positions|openings|vacancies)', text_l)
    if m:
        slots = int(m.group(1))

    role_match = re.search(r'^(.{3,50})', text.strip())
    role = role_match.group(1).strip() if role_match else "Custom Role"

    return {
        "role": role,
        "required_skills": required_skills,
        "or_groups": [],
        "preferred_skills": preferred_skills,
        "cgpa_min": cgpa_min,
        "slots": slots,
    }
