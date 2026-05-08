"""Job description analyzer.

Returns:
{
    "role_title": str,
    "seniority": str,
    "required_skills": [str],   # canonical
    "preferred_skills": [str],  # canonical
    "keywords": [(term, weight)],
    "responsibilities": [str],
    "raw_text": str,
}
"""

from __future__ import annotations

import re
from collections import Counter

from skills_db import find_skills, canonicalize

SECTION_HEADERS = {
    "required": [
        "requirements", "required", "must have", "must-have", "qualifications",
        "minimum qualifications", "what you need", "what you'll need",
        "what we're looking for", "basic qualifications", "you have",
    ],
    "preferred": [
        "preferred", "nice to have", "nice-to-have", "bonus", "plus",
        "preferred qualifications", "good to have", "additional", "what would help",
        "preferred skills",
    ],
    "responsibilities": [
        "responsibilities", "what you'll do", "what you will do", "the role",
        "your role", "duties", "day to day", "day-to-day",
    ],
}

SENIORITY_HINTS = [
    ("intern", "intern"),
    ("internship", "intern"),
    ("graduate", "junior"),
    ("entry", "junior"),
    ("junior", "junior"),
    ("mid-level", "mid"),
    ("mid level", "mid"),
    ("senior", "senior"),
    ("lead", "lead"),
    ("staff", "staff"),
    ("principal", "principal"),
    ("manager", "manager"),
    ("director", "director"),
    ("head of", "head"),
]

STOPWORDS = set("""
a an and are as at be been being but by could do does for from had has have he her him his how
i if in into is it its just may me might must my of on or our out over she should so some such
than that the their them then there these they this those to too us was we were what when where
which while who whom why will with would you your yours yourself yourselves it's they're we're
also any all can each every other than which while etc e.g i.e
team teams role roles work working ability strong excellent good experience years year
""".split())

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]{1,}")

# Tokens that look like keywords but are JD metadata or company puffery, not
# things a candidate can credibly add to their CV. Filtered AFTER unigram/bigram
# extraction so we don't break bigram detection (e.g. "data engineer" still works
# even though "engineer" alone is in this set).
_NOISE_UNIGRAMS = {
    # Generic role / org nouns
    "engineer", "engineers", "developer", "developers",
    "scientist", "scientists", "analyst", "analysts",
    "intern", "interns", "internship", "internships",
    "candidate", "candidates", "applicant", "applicants",
    "position", "positions", "opportunity", "opportunities",
    "company", "companies", "people", "everyone", "everyday",
    "responsibility", "responsibilities", "qualification", "qualifications",
    "requirement", "requirements", "duty", "duties",
    # Generic degree nouns
    "bachelor", "bachelors", "master", "masters", "phd", "degree", "degrees",
    "graduate", "graduates", "graduation", "undergraduate",
    # Common big-tech / consulting company names that often appear in JDs
    "amazon", "microsoft", "google", "meta", "facebook", "apple", "openai",
    "anthropic", "netflix", "uber", "airbnb", "tesla", "salesforce",
    "oracle", "ibm", "intel", "nvidia", "samsung", "sony",
    "deloitte", "accenture", "tcs", "infosys", "wipro", "cognizant", "capgemini",
    "stripe", "shopify", "atlassian", "twilio",
}

# Bigrams that always read as JD-fragment noise rather than skills.
_NOISE_BIGRAMS = {
    "science computer",      # broken n-gram from "Computer Science, Computer Engineering"
    "engineering related",   # broken n-gram from "engineering, or related field"
    "related field", "related fields", "or related",
    "computer science",      # degree field — almost never a literal CV-keyword gap worth flagging
    "computer engineering",
    "internship maximum", "internship minimum",
}


def _is_noise_keyword(term: str) -> bool:
    if term in _NOISE_BIGRAMS:
        return True
    parts = term.split()
    if len(parts) == 1 and parts[0] in _NOISE_UNIGRAMS:
        return True
    if len(parts) > 1 and all(p in _NOISE_UNIGRAMS for p in parts):
        return True
    return False


def _split_into_subsections(text: str) -> dict[str, str]:
    """Split JD by visible section markers; everything before the first marker is 'overview'."""
    lines = text.splitlines()
    sections: dict[str, list[str]] = {"overview": []}
    current = "overview"

    for line in lines:
        norm = line.strip().rstrip(":").lower()
        matched = None
        for section, headers in SECTION_HEADERS.items():
            if any(norm == h or norm.startswith(h + ":") or (norm.startswith(h) and len(norm) <= len(h) + 5)
                   for h in headers):
                matched = section
                break
        if matched:
            current = matched
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)

    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _bullets(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        s = re.sub(r"^[\-\*•●◦▪‣⁃·\d.)]+\s*", "", s).strip()
        if s:
            out.append(s)
    return out


def _detect_role_title(text: str) -> str:
    for line in text.splitlines()[:10]:
        s = line.strip()
        if 3 <= len(s) <= 80 and any(c.isalpha() for c in s) and not s.endswith(":"):
            return s
    return ""


def _detect_seniority(text: str) -> str:
    low = text.lower()
    for hint, label in SENIORITY_HINTS:
        if re.search(rf"\b{re.escape(hint)}\b", low):
            return label
    return "unspecified"


def _keyword_weights(text: str, top_k: int = 30) -> list[tuple[str, float]]:
    """Top-k frequency-weighted keywords (single tokens + bigrams), excluding stopwords."""
    tokens = [t.lower() for t in WORD_RE.findall(text)]
    tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 2]

    unigram_counts = Counter(tokens)
    bigrams = [f"{a} {b}" for a, b in zip(tokens, tokens[1:]) if a not in STOPWORDS and b not in STOPWORDS]
    bigram_counts = Counter(bigrams)

    combined: list[tuple[str, float]] = []
    for term, count in unigram_counts.items():
        combined.append((term, float(count)))
    for term, count in bigram_counts.items():
        if count >= 2:
            combined.append((term, count * 1.5))

    combined.sort(key=lambda x: x[1], reverse=True)
    seen, out = set(), []
    for term, w in combined:
        if term in seen:
            continue
        seen.add(term)
        if _is_noise_keyword(term):
            continue
        out.append((term, w))
        if len(out) >= top_k:
            break
    return out


def analyze_jd(text: str) -> dict:
    text = text.strip()
    if not text:
        return {
            "role_title": "",
            "seniority": "unspecified",
            "required_skills": [],
            "preferred_skills": [],
            "keywords": [],
            "responsibilities": [],
            "raw_text": "",
        }

    sections = _split_into_subsections(text)
    overview = sections.get("overview", "")
    required_text = sections.get("required", "")
    preferred_text = sections.get("preferred", "")
    responsibilities_text = sections.get("responsibilities", "")

    if not required_text and not preferred_text:
        all_skills = find_skills(text)
        required = sorted(all_skills)
        preferred: list[str] = []
    else:
        required = sorted(find_skills(required_text + "\n" + overview + "\n" + responsibilities_text))
        preferred_only = find_skills(preferred_text) - set(required)
        preferred = sorted(preferred_only)
        if not required:
            required = sorted(find_skills(text))

    return {
        "role_title": _detect_role_title(text),
        "seniority": _detect_seniority(text),
        "required_skills": required,
        "preferred_skills": preferred,
        "keywords": _keyword_weights(text),
        "responsibilities": _bullets(responsibilities_text) if responsibilities_text else _bullets(overview)[:10],
        "raw_text": text,
    }
