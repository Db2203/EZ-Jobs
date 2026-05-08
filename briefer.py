"""Render a Markdown brief that the user pastes into Claude Code.

The brief contains everything Claude Code needs to rewrite the CV:
- the JD context
- the deterministic ATS score and where it loses points
- the user's weak bullets verbatim
- hard rules Claude Code must follow (especially: no fabrication)
- a ready-to-paste prompt at the bottom
"""

from __future__ import annotations

import re
from datetime import datetime

from scorer import ScoreReport


HARD_RULES = """
1. **No fabrication.** Only restate what is already in the CV. Do not invent jobs, employers, dates, technologies, certifications, awards, team sizes, or numerical results. If a metric is not in the source CV, do not introduce one.
2. **Preserve factual fields verbatim:** company names, job titles, employment dates, degree names, institution names, graduation dates. (Fix obvious typos only.)
3. **Only inject a missing keyword/skill if existing wording credibly supports it.** If the JD asks for "Kubernetes" and the candidate has only mentioned "Docker", do NOT add Kubernetes — flag it as an honest gap instead.
4. **Tone:** confident, concrete, recruiter-friendly. Past tense for past roles, present tense for current. No personal pronouns. No fluff ("results-oriented professional").
5. **Each bullet:** start with a strong action verb, describe scope/method, end with measurable impact when the source bullet has impact data. 1–2 lines.
6. **Preserve the source CV's formatting exactly.** Make a byte-for-byte copy of the source DOCX with `shutil.copy()` first, then open the COPY with python-docx and edit `run.text` on existing paragraphs. Never recreate the file from scratch. Every paragraph style, font, color, font size, spacing, bullet character, table, column, header/footer, and section structure must remain identical to the original. The output should look visually identical to the input — only the text content changes.
7. **Don't reorder.** Do not move paragraphs, bullets, sections, or tables. Don't add or remove paragraphs unless absolutely necessary. For skill additions, append to the existing skills paragraph rather than creating new ones.
8. **Preserve page count and stay within a length budget.** The output must have the same page count as the source. Each rewritten run's text must be ≤ 1.15× the character count of the original run; aim for ±5%. When in doubt, prefer the shorter, punchier rewrite — recruiters reward concision. If a JD-critical keyword genuinely needs an extra word and pushes a paragraph over budget, tighten a less-JD-relevant paragraph in the same section to compensate (still no whole-paragraph deletions).
""".strip()


BULLET_HINT_RULES = [
    (re.compile(r"^\s*(responsible|worked|helped|assisted|involved|tasked|duties)\b", re.I),
     "Replace the weak opener with a strong action verb (Built, Designed, Led, Shipped, Reduced, Migrated…)."),
    (re.compile(r"\b(various|multiple|several|many|some|a few)\b", re.I),
     "Replace vague quantifiers with the actual count or scope."),
    (re.compile(r"\b(team|teams)\b", re.I),
     "If you can, name the team size or your role within it."),
]
DEFAULT_BULLET_HINT = "Lead with an action verb and add a concrete metric (% improved, time saved, scale, $ impact) — only if the metric is real."


def _slug(text: str, fallback: str = "tailored", maxlen: int = 30) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return (text or fallback)[:maxlen]


def brief_basename(jd: dict, *, when: datetime | None = None) -> str:
    """Returns e.g. 'brief_software_engineer_intern_20260429-153012'."""
    when = when or datetime.now()
    role = _slug(jd.get("role_title", ""))
    return f"brief_{role}_{when.strftime('%Y%m%d-%H%M%S')}"


def _hint_for_bullet(bullet: str) -> str:
    for pattern, hint in BULLET_HINT_RULES:
        if pattern.search(bullet):
            return hint
    return DEFAULT_BULLET_HINT


def _has_skills_in_cv(cv: dict, skill: str) -> bool:
    """Loose check used to split missing-required into 'maybe-have' vs 'honest-gap'."""
    from parser import cv_to_text
    text = cv_to_text(cv).lower()
    if skill.lower() in text:
        return True
    tokens = re.split(r"[\s/,.+()-]+", skill.lower())
    tokens = [t for t in tokens if len(t) > 2]
    return bool(tokens) and all(t in text for t in tokens)


def _split_missing_required(cv: dict, missing: list[str]) -> tuple[list[str], list[str]]:
    """Soft heuristic: if the skill name (or all its parts) appears in the CV text,
    it's probably already there but uncanonicalised — Claude Code should surface it.
    Otherwise it's an honest gap the candidate doesn't have."""
    surface, gaps = [], []
    for skill in missing:
        (surface if _has_skills_in_cv(cv, skill) else gaps).append(skill)
    return surface, gaps


def _md_list(items: list[str], empty: str = "_(none)_") -> str:
    if not items:
        return empty
    return "\n".join(f"- {item}" for item in items)


def build_brief(
    cv: dict,
    jd: dict,
    score_report: ScoreReport,
    *,
    cv_filename: str,
    when: datetime | None = None,
) -> str:
    when = when or datetime.now()
    basename = brief_basename(jd, when=when)
    output_docx_name = f"cv_{_slug(jd.get('role_title', ''))}_{when.strftime('%Y%m%d-%H%M%S')}.docx"

    surface_required, honest_gaps = _split_missing_required(cv, score_report.missing_required_skills)
    weak_bullets = score_report.weak_bullets

    lines: list[str] = []

    lines.append(f"# CV rewrite brief — {jd.get('role_title') or 'Untitled role'}")
    lines.append("")
    lines.append(f"_Generated {when.strftime('%Y-%m-%d %H:%M:%S')}_")
    lines.append("")
    source_pages = cv.get("_meta", {}).get("source_pages")
    pages_label = f"{source_pages}" if isinstance(source_pages, int) and source_pages > 0 else "unknown"

    lines.append(f"- **Role:** {jd.get('role_title') or '—'}")
    lines.append(f"- **Seniority signal:** {jd.get('seniority') or 'unspecified'}")
    lines.append(f"- **Source CV:** `{cv_filename}`")
    lines.append(f"- **Source CV pages:** {pages_label}")
    lines.append(f"- **Current ATS score:** **{score_report.overall}/100**")
    lines.append("")

    lines.append("## Score breakdown")
    lines.append("")
    lines.append("| Category | Score | Weight |")
    lines.append("|---|---:|---:|")
    lines.append(f"| Keyword overlap | {score_report.keyword_match}/100 | 40% |")
    lines.append(f"| Required-skills coverage | {score_report.skills_coverage}/100 | 30% |")
    lines.append(f"| Format / structure | {score_report.format_quality}/100 | 15% |")
    lines.append(f"| Bullet quality | {score_report.bullet_quality}/100 | 15% |")
    lines.append("")
    if score_report.notes:
        for note in score_report.notes:
            lines.append(f"> {note}")
        lines.append("")

    lines.append("## Job context")
    lines.append("")
    if jd.get("responsibilities"):
        lines.append("**Top responsibilities (from JD):**")
        for r in jd["responsibilities"][:8]:
            lines.append(f"- {r}")
        lines.append("")
    lines.append("**Required skills (per JD):**")
    lines.append(_md_list(jd.get("required_skills", []), empty="_(none extracted)_"))
    lines.append("")
    lines.append("**Preferred / nice-to-have skills:**")
    lines.append(_md_list(jd.get("preferred_skills", []), empty="_(none extracted)_"))
    lines.append("")

    lines.append("## Gaps to address")
    lines.append("")
    lines.append("### Required skills the JD asks for that may need to be surfaced")
    lines.append(
        "_These look like they're already in your CV somewhere — Claude Code should make sure they appear "
        "in the Skills section AND in the bullets where the work happened._"
    )
    lines.append("")
    lines.append(_md_list(surface_required, empty="_All required skills already explicit ✓_"))
    lines.append("")
    lines.append("### Honest gaps (skills the JD wants that you don't have)")
    lines.append(
        "_DO NOT invent these. List them so the candidate knows what to learn / why this role might not fit._"
    )
    lines.append("")
    lines.append(_md_list(honest_gaps, empty="_None — every required skill is supported_"))
    lines.append("")
    lines.append("### Preferred skills missing")
    lines.append(_md_list(score_report.missing_preferred_skills, empty="_All present ✓_"))
    lines.append("")
    lines.append("### Top JD keywords missing from CV")
    lines.append(
        "_Some may already be implied by your experience — Claude Code should add them only where the existing "
        "work credibly supports the keyword._"
    )
    lines.append("")
    lines.append(_md_list(score_report.missing_keywords[:15], empty="_All present ✓_"))
    lines.append("")
    lines.append("### Structural / format issues")
    lines.append(_md_list(score_report.structural_issues, empty="_None_"))
    lines.append("")

    lines.append("## Bullets to rewrite (verbatim source)")
    lines.append("")
    if not weak_bullets:
        lines.append("_No weak bullets detected — bullets all start with action verbs and contain metrics._")
    else:
        lines.append(f"_{len(weak_bullets)} bullet(s) below need rewriting. Source text is exact._")
        lines.append("")
        for i, bullet in enumerate(weak_bullets, 1):
            hint = _hint_for_bullet(bullet)
            lines.append(f"**{i}.** Original:")
            lines.append("")
            lines.append(f"> {bullet}")
            lines.append("")
            lines.append(f"_Hint:_ {hint}")
            lines.append("")
    lines.append("")

    lines.append("## Hard rules for Claude Code (do not break)")
    lines.append("")
    lines.append(HARD_RULES)
    lines.append("")

    lines.append("## Ready-to-paste prompt for Claude Code")
    lines.append("")
    lines.append("Open Claude Code (`claude`) inside the folder containing this brief and your CV file, then paste:")
    lines.append("")
    if isinstance(source_pages, int) and source_pages > 0:
        page_constraint = (
            f"The source CV is **{source_pages} page(s)** — your rewrite must stay at "
            f"{source_pages} page(s)."
        )
    else:
        page_constraint = (
            "The source page count couldn't be detected — keep each paragraph close to its "
            "original length to avoid layout drift."
        )

    lines.append("```")
    lines.append(
        f"Read {basename}.md and my CV at ./{cv_filename}. Apply the rewrites from the brief while "
        f"preserving the source CV's exact visual formatting AND its page count. "
        f"{page_constraint}\n\n"
        f"Recipe (use python-docx — install with `pip install python-docx` if missing):\n"
        f"1. `import shutil; shutil.copy('{cv_filename}', '{output_docx_name}')` — make a byte-for-byte "
        f"copy first. Do NOT create a docx from scratch.\n"
        f"2. Open ONLY the copy: `from docx import Document; doc = Document('{output_docx_name}')`.\n"
        f"3. Walk paragraphs (and paragraphs inside tables / sections). For each weak bullet listed in the "
        f"brief, find the matching paragraph by fuzzy-matching the first ~40 chars of the original text. "
        f"Edit `run.text` on existing runs only — preserve every paragraph style, font, color, size, "
        f"spacing, bullet character, table, column, header, and section structure exactly.\n"
        f"4. **Length budget:** each rewritten run's text must be ≤ 1.15× the original's character count "
        f"(aim for ±5%). When in doubt, prefer the shorter, punchier rewrite — recruiters reward concision.\n"
        f"5. If a JD-critical keyword genuinely needs an extra word and pushes a paragraph over budget, "
        f"tighten a less-JD-relevant paragraph in the same section to compensate. Never delete whole "
        f"paragraphs.\n"
        f"6. For skill additions, append to the existing Skills paragraph using comma separation "
        f"(don't add new lines or paragraphs).\n"
        f"7. Do NOT reorder paragraphs, sections, or tables.\n"
        f"8. `doc.save('{output_docx_name}')`. Then for each paragraph you touched, print "
        f"`original_length → new_length (% delta)` so the user can verify the budget was respected. "
        f"Also list any honest gaps you refused to fake."
    )
    lines.append("```")
    lines.append("")

    return "\n".join(lines).rstrip() + "\n"
