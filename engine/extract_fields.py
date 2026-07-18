"""
Turns raw_text (from parser.py) into a structured resume dict.
Missing fields are explicitly None, never guessed.

Design decision (Tricky Part 3 — skill extraction from unstructured text):
We do NOT rely on finding a "Skills" section header. We maintain a vocabulary
of ~120 common tech terms + synonym map, and regex-search the ENTIRE raw text
(word-boundary matched, case-insensitive) — so a skill mentioned only inside a
project description or certification title is still caught. This is the
"predefined vocabulary" approach from the spec: fast and deterministic, but
rigid — it will miss skills phrased in ways not in our vocabulary/synonym list
(e.g. obscure or very new libraries), and it can't do the "implicit match"
(inferring REST API usage from a project description that never says the
words) — that inference is left to score_engine.py's implicit-match pass,
which does a lighter-weight contextual heuristic. Documented fully in
design_decisions.md.
"""

import re

# --- Grade normalisation (Section 3.2) ---

def normalize_cgpa(raw_value: str):
    """
    Returns (cgpa_on_10, confidence_note) or (None, note) if nothing found/ambiguous.
    """
    if not raw_value:
        return None, "No grade information found."

    # Percentage e.g. "79%" or "79 %"
    m = re.search(r'(\d{1,3}(?:\.\d+)?)\s*%', raw_value)
    if m:
        pct = float(m.group(1))
        return round(pct / 9.5, 2), None

    # GPA on 4-point scale e.g. "3.6/4" or "3.6 / 4.0" or "GPA: 3.6"
    m = re.search(r'(\d(?:\.\d+)?)\s*/\s*4(?:\.0)?', raw_value)
    if m:
        gpa = float(m.group(1))
        return round(gpa * 2.5, 2), None

    # CGPA on 10-point scale e.g. "8.4/10" or "8.4 CGPA"
    m = re.search(r'(\d(?:\.\d+)?)\s*/\s*10', raw_value)
    if m:
        return round(float(m.group(1)), 2), None

    # Bare number with no scale context — ambiguous per spec 3.2
    m = re.search(r'\b(\d(?:\.\d+)?)\b', raw_value)
    if m:
        val = float(m.group(1))
        if val <= 4.0:
            return round(val * 2.5, 2), "Ambiguous scale — assumed 4-point GPA (Low confidence)."
        elif val <= 10.0:
            return round(val, 2), "Ambiguous scale — assumed 10-point CGPA (Low confidence)."
    return None, "Grade value found but scale could not be determined."


def find_cgpa_line(text: str):
    patterns = [
        r'(?:CGPA|GPA)\s*[:\-]?\s*(\d(?:\.\d+)?\s*/\s*(?:10|4(?:\.0)?))',
        r'(\d(?:\.\d+)?\s*%)',
        r'(?:CGPA|GPA)\s*[:\-]?\s*(\d(?:\.\d+)?)',
        r'(\d(?:\.\d+)?)\s*/\s*10',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


# --- Contact info ---

EMAIL_RE = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
PHONE_RE = re.compile(r'(?:\+91[\s-]?)?[6-9]\d{9}\b')

def extract_email(text):
    m = EMAIL_RE.search(text)
    return m.group(0) if m else None

def extract_phone(text):
    m = PHONE_RE.search(text)
    return m.group(0) if m else None

def extract_name(text):
    # Heuristic: first non-empty line that isn't an email/phone/URL and is short (<=4 words)
    for line in text.strip().splitlines():
        line = line.strip()
        if not line or EMAIL_RE.search(line) or PHONE_RE.search(line) or "http" in line.lower():
            continue
        words = line.split()
        if 1 <= len(words) <= 4 and all(w.replace(".", "").isalpha() for w in words):
            return line.title()
        break  # only check the very first content line, else bail to None
    return None


# --- Skills vocabulary + synonyms (Tricky Part 3) ---

import os
import json

SYNONYMS_FILE = os.path.join(os.path.dirname(__file__), "skill_synonyms.json")

DEFAULT_SKILL_SYNONYMS = {
    "react.js": ["react.js", "reactjs", "react js", "react"],
    "next.js": ["next.js", "nextjs"],
    "node.js": ["node.js", "nodejs", "node"],
    "typescript": ["typescript", "ts"],
    "javascript": ["javascript", "js", "es6"],
    "postgresql": ["postgresql", "postgres"],
    "mysql": ["mysql"],
    "mongodb": ["mongodb", "mongo"],
    "sql": ["sql", "database", "databases", "rdbms"],
    "nosql": ["nosql"],
    "rest api": ["rest api", "restful api", "rest apis", "api development", "web apis"],
    "graphql": ["graphql"],
    "docker": ["docker", "containerization"],
    "git": ["git", "github", "version control"],
    "jwt": ["jwt", "json web token"],
    "oauth": ["oauth", "oauth2"],
    "redux": ["redux"],
    "zustand": ["zustand"],
    "jest": ["jest", "unit testing", "unit test"],
    "html": ["html", "html5"],
    "css": ["css", "css3"],
    "firebase": ["firebase"],
    "ci/cd": ["ci/cd", "cicd", "continuous integration"],
    "python": ["python"],
    "java": ["java"],
    "postman": ["postman"],
    "swagger": ["swagger", "openapi"],
    "json": ["json"],
    "webhook": ["webhook", "webhooks"],
    "redis": ["redis"],
    "aws": ["aws", "cloud", "cloud basics", "amazon web services"],
    "azure": ["azure"],
    "responsive design": ["responsive design", "responsive"],
    "api documentation": ["api documentation", "swagger docs", "postman docs"],
}

if os.path.exists(SYNONYMS_FILE):
    try:
        with open(SYNONYMS_FILE, "r") as f:
            SKILL_SYNONYMS = json.load(f)
    except Exception:
        SKILL_SYNONYMS = DEFAULT_SKILL_SYNONYMS.copy()
else:
    SKILL_SYNONYMS = DEFAULT_SKILL_SYNONYMS.copy()

def save_synonyms():
    try:
        with open(SYNONYMS_FILE, "w") as f:
            json.dump(SKILL_SYNONYMS, f, indent=4)
    except Exception as e:
        print(f"Error saving synonyms: {e}")

def add_synonym(canonical: str, variant: str):
    canonical_l = canonical.lower().strip()
    variant_l = variant.lower().strip()
    if not canonical_l or not variant_l:
        return False
        
    if canonical_l not in SKILL_SYNONYMS:
        SKILL_SYNONYMS[canonical_l] = [canonical_l]
        
    if variant_l not in SKILL_SYNONYMS[canonical_l]:
        SKILL_SYNONYMS[canonical_l].append(variant_l)
        save_synonyms()
        return True
    return False


def extract_skills(text: str):
    text_l = text.lower()
    found = set()
    for canonical, variants in SKILL_SYNONYMS.items():
        for v in variants:
            if re.search(r'\b' + re.escape(v) + r'\b', text_l):
                found.add(canonical)
                break
    return sorted(found)


# --- Projects / experience (lightweight section-based extraction) ---

SECTION_HEADERS = {
    "education": ["education", "academic"],
    "skills": ["skills", "technical skills", "technologies"],
    "projects": ["projects", "personal projects", "academic projects"],
    "experience": ["experience", "internship", "work experience", "internships"],
    "certifications": ["certifications", "courses", "certificates"],
}

def split_sections(text: str):
    lines = text.splitlines()
    sections = {}
    current = "header"
    sections[current] = []
    for line in lines:
        stripped = line.strip().lower()
        matched = None
        for key, headers in SECTION_HEADERS.items():
            if any(stripped == h or (len(stripped) < 30 and h in stripped) for h in headers):
                matched = key
                break
        if matched:
            current = matched
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def extract_projects(section_text: str):
    if not section_text:
        return []
    lines = [l.strip("•-* \t") for l in section_text.splitlines() if l.strip()]
    projects = []
    for line in lines:
        if len(line) > 15:
            title = line.split(":")[0].split("-")[0].strip()[:60]
            projects.append({"title": title, "description": line})
    return projects[:10]


def extract_experience(section_text: str):
    if not section_text:
        return []
    entries = []
    for line in section_text.splitlines():
        line = line.strip("•-* \t")
        if len(line) > 10:
            entries.append(line)
    return entries[:10]


def extract_fields(raw_text: str) -> dict:
    sections = split_sections(raw_text)
    cgpa_raw = find_cgpa_line(raw_text)
    cgpa_norm, cgpa_note = normalize_cgpa(cgpa_raw) if cgpa_raw else (None, "No CGPA/percentage/GPA found in resume.")

    return {
        "name": extract_name(raw_text),
        "email": extract_email(raw_text),
        "phone": extract_phone(raw_text),
        "college": _extract_college(sections.get("education", "") or raw_text),
        "degree": _extract_degree(sections.get("education", "") or raw_text),
        "graduation_year": _extract_grad_year(raw_text),
        "cgpa_raw": cgpa_raw,
        "cgpa_normalized": cgpa_norm,
        "cgpa_note": cgpa_note,
        "skills": extract_skills(raw_text),
        "projects": extract_projects(sections.get("projects", "")),
        "experience": extract_experience(sections.get("experience", "")),
        "certifications": [l.strip("•-* \t") for l in sections.get("certifications", "").splitlines() if l.strip()],
    }


def _extract_college(text):
    m = re.search(r'([A-Z][A-Za-z.& ]{5,60}(?:College|Institute|University|Academy)[A-Za-z ]*)', text)
    return m.group(1).strip() if m else None

def _extract_degree(text):
    m = re.search(r'(B\.?E\.?|B\.?Tech|M\.?Tech|BCA|MCA|B\.?Sc)[.,]?\s*(?:in)?\s*([A-Za-z &]{0,40})', text, re.IGNORECASE)
    if m:
        return (m.group(0)).strip()
    return None

def _extract_grad_year(text):
    m = re.search(r'(20[2-3]\d)\b', text)
    return m.group(1) if m else None
