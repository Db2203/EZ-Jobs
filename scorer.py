"""Deterministic ATS score for a parsed CV against an analyzed JD."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from parser import all_bullets, cv_to_text
from skills_db import find_skills

ACTION_VERBS = set("""
achieved analyzed architected automated built collaborated created delivered designed developed
directed engineered established executed implemented improved increased influenced integrated
launched led maintained managed migrated optimized orchestrated owned partnered performed
prioritized produced redesigned reduced refactored researched scaled shipped solved spearheaded
streamlined translated transformed wrote published deployed mentored coached presented authored
configured deployed debugged investigated prototyped pioneered measured benchmarked
""".split())

NUM_RE = re.compile(r"\b\d+(\.\d+)?%?|\$\d|\b\d+[kKmMbB]\b")
WEAK_OPENERS = {"responsible", "worked", "helped", "assisted", "involved", "tasked", "duties"}


@dataclass
class ScoreReport:
    overall: int
    keyword_match: int
    skills_coverage: int
    format_quality: int
    bullet_quality: int
    missing_required_skills: list[str]
    missing_preferred_skills: list[str]
    missing_keywords: list[str]
    weak_bullets: list[str]
    structural_issues: list[str]
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "keyword_match": self.keyword_match,
            "skills_coverage": self.skills_coverage,
            "format_quality": self.format_quality,
            "bullet_quality": self.bullet_quality,
            "missing_required_skills": self.missing_required_skills,
            "missing_preferred_skills": self.missing_preferred_skills,
            "missing_keywords": self.missing_keywords,
            "weak_bullets": self.weak_bullets,
            "structural_issues": self.structural_issues,
            "notes": self.notes,
        }


def _keyword_match_score(cv_text: str, jd_text: str) -> int:
    if not cv_text.strip() or not jd_text.strip():
        return 0
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1)
    try:
        matrix = vec.fit_transform([jd_text, cv_text])
    except ValueError:
        return 0
    sim = cosine_similarity(matrix[0:1], matrix[1:2])[0, 0]
    return int(round(min(1.0, sim * 1.3) * 100))


def _skills_coverage(cv_text: str, required: list[str], preferred: list[str]) -> tuple[int, list[str], list[str]]:
    cv_skills = find_skills(cv_text)
    missing_req = [s for s in required if s not in cv_skills]
    missing_pref = [s for s in preferred if s not in cv_skills]

    if not required and not preferred:
        return 80, [], []

    req_total = len(required)
    pref_total = len(preferred)
    req_hit = req_total - len(missing_req)
    pref_hit = pref_total - len(missing_pref)

    if req_total and pref_total:
        score = (req_hit / req_total) * 0.85 + (pref_hit / pref_total) * 0.15
    elif req_total:
        score = req_hit / req_total
    else:
        score = pref_hit / pref_total
    return int(round(score * 100)), missing_req, missing_pref


def _format_quality(cv: dict) -> tuple[int, list[str]]:
    issues: list[str] = []
    score = 100
    contact = cv.get("contact", {})
    if not contact.get("email"):
        issues.append("No email address detected.")
        score -= 15
    if not contact.get("phone"):
        issues.append("No phone number detected.")
        score -= 10
    if not contact.get("name"):
        issues.append("Couldn't detect a name in the header.")
        score -= 5
    if not cv.get("experience") and not cv.get("projects"):
        issues.append("No Experience or Projects section detected — ATS may flag this CV as incomplete.")
        score -= 25
    if not cv.get("education"):
        issues.append("No Education section detected.")
        score -= 10
    if not cv.get("skills"):
        issues.append("No Skills section detected — keyword density suffers without one.")
        score -= 15
    issues.extend(cv.get("_meta", {}).get("warnings", []))
    if any("multi-column" in w.lower() for w in cv.get("_meta", {}).get("warnings", [])):
        score -= 20
    if any("table" in w.lower() for w in cv.get("_meta", {}).get("warnings", [])):
        score -= 10
    return max(0, score), issues


def _bullet_quality(cv: dict) -> tuple[int, list[str]]:
    """Score and weak-list bullets.

    A bullet that starts with an action verb AND contains a number is "ideal" (1.0).
    Action-without-metric and metric-without-action both get partial credit so a
    student CV with strong verbs but no hard numbers doesn't score 0/100. Only
    bullets with truly weak openers ("responsible for…", "worked on…") or with
    neither an action verb nor a metric are flagged for rewriting.
    """
    bullets = all_bullets(cv)
    if not bullets:
        return 0, []
    weak: list[str] = []
    score_sum = 0.0
    for b in bullets:
        first = re.split(r"\s+", b.strip(), maxsplit=1)[0].lower().rstrip(",.")
        has_action = first in ACTION_VERBS
        has_number = bool(NUM_RE.search(b))
        is_weak_opener = first in WEAK_OPENERS
        if is_weak_opener:
            weak.append(b)
            continue
        if has_action and has_number:
            score_sum += 1.0
        elif has_action:
            score_sum += 0.6
        elif has_number:
            score_sum += 0.4
            weak.append(b)
        else:
            weak.append(b)
    score = int(round((score_sum / len(bullets)) * 100))
    return score, weak


def _missing_keywords(cv_text: str, jd_keywords: list[tuple[str, float]], limit: int = 15) -> list[str]:
    cv_low = cv_text.lower()
    missing: list[str] = []
    for term, _w in jd_keywords:
        if term.lower() not in cv_low:
            missing.append(term)
        if len(missing) >= limit:
            break
    return missing


def score(cv: dict, jd: dict) -> ScoreReport:
    cv_text = cv_to_text(cv)
    jd_text = jd.get("raw_text", "")

    keyword_match = _keyword_match_score(cv_text, jd_text)
    skills_pct, missing_req, missing_pref = _skills_coverage(
        cv_text, jd.get("required_skills", []), jd.get("preferred_skills", [])
    )
    format_pct, structural_issues = _format_quality(cv)
    bullet_pct, weak_bullets = _bullet_quality(cv)
    missing_kw = _missing_keywords(cv_text, jd.get("keywords", []))

    overall = int(round(
        keyword_match * 0.40
        + skills_pct * 0.30
        + format_pct * 0.15
        + bullet_pct * 0.15
    ))

    notes: list[str] = []
    if overall >= 85:
        notes.append("Strong match — apply with confidence.")
    elif overall >= 70:
        notes.append("Decent match. A targeted rewrite should push this above 85.")
    elif overall >= 50:
        notes.append("Moderate match. Several keywords/skills are missing — rewrite recommended.")
    else:
        notes.append("Weak match. Significant gaps; consider whether this role aligns with your background.")

    return ScoreReport(
        overall=overall,
        keyword_match=keyword_match,
        skills_coverage=skills_pct,
        format_quality=format_pct,
        bullet_quality=bullet_pct,
        missing_required_skills=missing_req,
        missing_preferred_skills=missing_pref,
        missing_keywords=missing_kw,
        weak_bullets=weak_bullets,
        structural_issues=structural_issues,
        notes=notes,
    )
