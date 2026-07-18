"""
Stage 2 — Scoring & Matching Engine.

Weighting (documented per spec 4.1 — this is our design decision):
  Required skills: 45 pts   Preferred skills: 15 pts
  CGPA:            15 pts   Projects/experience depth: 15 pts
  Signal-conflict adjustment: +/- up to 10 pts (see resolve_conflicts)
Total: 100, then confidence-capped by parse quality (Tricky Part 4).

Tricky Part 4 — parse quality -> confidence (hard rule, not a suggestion):
  Clean parse   -> confidence can be High/Medium/Low based on score clarity
  Partial parse -> confidence capped at Medium, regardless of score
  Failed parse  -> NO score produced. Output is a flag + "recommend human review".
"""

from .extract_fields import SKILL_SYNONYMS


def _skill_present(skill_canonical, candidate_skills):
    return skill_canonical.lower() in [s.lower() for s in candidate_skills]


def _partial_skill_match(required_skill, candidate_skills, raw_text):
    """Very lightweight partial/implicit match heuristic (spec 4.1)."""
    req_l = required_skill.lower()
    # partial: e.g. JD wants "postgresql", candidate has generic "sql"/"database"
    if req_l in ("postgresql", "mysql") and _skill_present("sql", candidate_skills):
        return "partial"
    # implicit: candidate never states the term but project text implies it
    if req_l == "rest api" and raw_text and re.search(r'\bapi\b', raw_text, re.IGNORECASE):
        return "implicit"
    return None


import re


def score_skills(required, or_groups, preferred, candidate_skills, raw_text):
    reasons = []
    req_hits, req_total = 0, 0
    matched_or_groups = 0

    handled_by_or = set()
    for group in (or_groups or []):
        req_total += 1
        handled_by_or.update(g.lower() for g in group)
        if any(_skill_present(g, candidate_skills) for g in group):
            req_hits += 1
            matched_or_groups += 1
        else:
            reasons.append(f"Missing all of required option group: {'/'.join(group)}")

    for skill in required:
        if skill.lower() in handled_by_or:
            continue
        req_total += 1
        if _skill_present(skill, candidate_skills):
            req_hits += 1
        else:
            match_type = _partial_skill_match(skill, candidate_skills, raw_text)
            if match_type == "partial":
                req_hits += 0.5
                reasons.append(f"Partial match on required skill '{skill}' (related term found, flagged).")
            elif match_type == "implicit":
                req_hits += 0.4
                reasons.append(f"Implicit match on required skill '{skill}' inferred from project text (Low confidence).")
            else:
                reasons.append(f"Missing required skill: {skill}")

    req_score = (req_hits / req_total) if req_total else 1.0

    pref_hits = sum(1 for s in preferred if _skill_present(s, candidate_skills))
    pref_score = (pref_hits / len(preferred)) if preferred else 0.0
    if pref_hits:
        reasons.append(f"Matched {pref_hits}/{len(preferred)} preferred skills.")

    return req_score, pref_score, reasons


def resolve_conflicts(cgpa, projects, experience, skill_req_score, degree_is_cs, reasons):
    """Tricky Part 4.2 — documented signal-conflict adjustments, capped at +/-10."""
    adj = 0
    has_projects = len(projects) > 0
    has_experience = len(experience) > 0

    if cgpa is not None and cgpa >= 8.5 and not has_projects:
        adj -= 5
        reasons.append("High CGPA but no listed projects — weak practical signal, scored down.")
    if cgpa is not None and cgpa < 6.5 and (has_projects or has_experience):
        adj += 3
        reasons.append("Below-average CGPA offset by demonstrated project/experience work.")
    if skill_req_score >= 0.9 and degree_is_cs is False:
        adj -= 3
        reasons.append("Strong skill match despite non-CS degree background — flagged for review, minor deduction.")
    return max(-10, min(10, adj)), reasons


def score_candidate(parsed_fields: dict, jd: dict, parse_status: str):
    """
    Returns a dict: score (0-100 or None), confidence, reasons (<=3 bullets), flags.
    """
    if parse_status == "Failed":
        return {
            "score": None,
            "confidence": None,
            "reasons": ["Resume failed to parse — no reliable data extracted."],
            "recommendation": "Recommend human review.",
            "parse_status": "Failed",
        }

    cgpa = parsed_fields.get("cgpa_normalized")
    skills = parsed_fields.get("skills", [])
    raw_text_hint = " ".join(p.get("description", "") for p in parsed_fields.get("projects", []))

    req_score, pref_score, skill_reasons = score_skills(
        jd["required_skills"], jd.get("or_groups", []), jd["preferred_skills"], skills, raw_text_hint
    )

    cgpa_min = jd["cgpa_min"]
    if cgpa is None:
        cgpa_score = 0.5  # unknown -> neutral-low, flagged
        skill_reasons.append("CGPA could not be determined from resume — neutral score applied.")
    elif cgpa >= cgpa_min:
        cgpa_score = 1.0
    else:
        cgpa_score = max(0, 1 - (cgpa_min - cgpa) / cgpa_min)
        skill_reasons.append(f"CGPA {cgpa} is below the {cgpa_min} minimum for this role.")

    depth_score = min(1.0, 0.25 * len(parsed_fields.get("projects", [])) + 0.25 * len(parsed_fields.get("experience", [])))

    base = (req_score * 45) + (pref_score * 15) + (cgpa_score * 15) + (depth_score * 15)

    degree = (parsed_fields.get("degree") or "").lower()
    degree_is_cs = ("computer" in degree or "cse" in degree or "it" in degree or "information" in degree) if degree else None

    adj, skill_reasons = resolve_conflicts(
        cgpa, parsed_fields.get("projects", []), parsed_fields.get("experience", []),
        req_score, degree_is_cs, skill_reasons
    )

    score = round(max(0, min(100, base + adj)), 1)

    # Confidence (Tricky Part 4 — hard rule)
    if parse_status == "Partial":
        confidence = "Medium" if score >= 50 else "Low"
    else:  # Clean
        if cgpa is None or (parsed_fields.get("cgpa_note") and "Ambiguous" in str(parsed_fields.get("cgpa_note"))):
            confidence = "Medium"
        elif req_score in (0.0, 1.0) and score > 70 or score < 30:
            confidence = "High"
        else:
            confidence = "Medium"

    top_reasons = (skill_reasons[:3] if skill_reasons else ["No significant match/mismatch signals found."])
    while len(top_reasons) < 3:
        top_reasons.append("—")

    return {
        "score": score,
        "confidence": confidence,
        "reasons": top_reasons[:3],
        "recommendation": None,
        "parse_status": parse_status,
    }


def shortlist_for_jd(candidates: list, jd: dict):
    """
    candidates: list of dicts with keys: file_name, fields, parse_status, score_result
    Applies slot awareness (spec 4.3): top N by score -> Shortlist, rest -> Reserve,
    Failed parses go to a separate review list, never silently dropped.
    """
    def get_final_score(c):
        override = c["fields"].get("override_score") if isinstance(c.get("fields"), dict) else None
        if override is not None:
            return override
        return c["score_result"].get("score")

    scored = [c for c in candidates if get_final_score(c) is not None]
    failed = [c for c in candidates if get_final_score(c) is None]

    scored.sort(key=get_final_score, reverse=True)
    
    min_cutoff = jd.get("min_score_cutoff")
    slots = jd.get("slots", 3)
    if min_cutoff is not None:
        eligible = [c for c in scored if get_final_score(c) >= min_cutoff]
        non_eligible = [c for c in scored if get_final_score(c) < min_cutoff]
        
        # Sort eligible candidates
        eligible.sort(key=get_final_score, reverse=True)
        
        shortlist = eligible[:slots]
        reserve = eligible[slots:] + non_eligible
        cutoff_used = min_cutoff
    else:
        shortlist = scored[:slots]
        reserve = scored[slots:]
        cutoff_used = get_final_score(shortlist[-1]) if shortlist else None

    return {
        "role": jd["role"],
        "slots": slots,
        "candidates_evaluated": len(candidates),
        "shortlisted": len(shortlist),
        "score_cutoff_used": cutoff_used,
        "parse_failures": len(failed),
        "shortlist": shortlist,
        "reserve": reserve,
        "failed_parse_review": failed,
    }
