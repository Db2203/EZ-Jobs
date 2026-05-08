"""Heuristic JD cleaner.

Removes noise that distorts ATS scoring without inverting true signals:
- duplicate / near-duplicate paragraphs (same block pasted twice)
- boilerplate sections (security clearance, EEO, perks, application timeline)
- trailing legalese paragraphs

Output: (cleaned_text, metadata) — metadata is shown in the UI so the user
can spot-check what was dropped.
"""

from __future__ import annotations

import re

from skills_db import find_hard_skills, find_skills


# Section headers we drop unconditionally.
_BOILERPLATE_HEADERS = (
    "other requirements",
    "background check",
    "security clearance",
    "security screening",
    "eeo",
    "equal opportunity",
    "equal employment",
    "diversity",
    "inclusion",
    "benefits",
    "perks",
    "compensation",
    "salary",
    "pay range",
    "pay transparency",
    "how to apply",
    "next steps",
    "interview process",
    "hiring process",
    "what we offer",
    "why join us",
    "why work here",
    # "About the team" / similar — almost always intern perks + soft fluff that
    # accidentally mention soft skills like "leadership" or "writing", which then
    # leaked into required-skills. Drop unconditionally.
    "about the team",
    "about the role",
    "a day in the life",
    "what to expect",
    "your day to day",
)

# About-company style headers — drop ONLY if the body has zero HARD (non-soft)
# skills (a stack mention is a real signal worth keeping; "leadership" is not).
_ABOUT_US_HEADERS = (
    "about us",
    "who we are",
    "our story",
    "company overview",
    "the company",
    "about the company",
    "about microsoft",
    "about amazon",
    "about google",
)

# Section headers we always keep, even if they happen to match a drop pattern above.
_KEEP_HEADERS = (
    "overview",
    "summary",
    "responsibilities",
    "what you'll do",
    "what you will do",
    "the role",
    "your role",
    "duties",
    "qualifications",
    "required",
    "required qualifications",
    "minimum qualifications",
    "preferred",
    "preferred qualifications",
    "nice to have",
    "must have",
    "skills",
    "key skills",
    "experience required",
)

# Lines whose mere presence makes a paragraph legalese trailer-fluff.
_LEGALESE_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in [
        r"this position will be open for (a |at )?minimum of",
        r"applications?\s+accepted\s+on\s+an\s+ongoing\s+basis",
        r"\bwe are committed to\b",
        r"\bwe are an equal opportunity employer\b",
        r"\bequal opportunity employer\b",
        r"must be (legally )?authorized to work",
        r"\be-?verify\b",
        r"reasonable accommodation",
        r"this (job )?(posting|position) (does not|is not).*sponsor",
    ]
]


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _is_header_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 80:
        return False
    # Ends with ":" and is short → header (e.g. "What You Will Do:")
    if s.endswith(":"):
        words = s.rstrip(":").split()
        return 1 <= len(words) <= 6
    # All caps short → header (e.g. "RESPONSIBILITIES")
    if s == s.upper() and len(s.split()) <= 6 and any(c.isalpha() for c in s):
        return True
    # Single capitalised alpha word → header (e.g. "Overview", "Qualifications")
    if len(s.split()) == 1 and s[0].isupper() and s.replace("-", "").isalpha():
        return True
    # Short capitalised line with no sentence punctuation → header
    # (e.g. "About the team", "Key job responsibilities", "A day in the life",
    # "Basic Qualifications", "Preferred Qualifications").
    words = s.split()
    if (1 <= len(words) <= 6
            and s[-1] not in ".!?:"  # already handled trailing colon above
            and "," not in s
            and ";" not in s
            and any(c.isalpha() for c in s)
            and s[0].isupper()):
        return True
    return False


def _header_matches(header_norm: str, patterns: tuple[str, ...]) -> bool:
    for p in patterns:
        if header_norm == p or header_norm.startswith(p + " ") or header_norm.startswith(p + ":"):
            return True
    return False


def _split_paragraphs(text: str) -> list[str]:
    """Blank-line-separated paragraphs; trims internal trailing whitespace."""
    paras: list[str] = []
    buf: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not line.strip():
            if buf:
                paras.append("\n".join(buf))
                buf = []
        else:
            buf.append(line.rstrip())
    if buf:
        paras.append("\n".join(buf))
    return paras


def _bag(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", text.lower()))


def _is_near_duplicate(a: str, b: str, threshold: float = 0.9) -> bool:
    ba, bb = _bag(a), _bag(b)
    if not ba or not bb:
        return a.strip() == b.strip()
    inter = ba & bb
    union = ba | bb
    return (len(inter) / len(union)) >= threshold


def _is_legalese(paragraph: str) -> bool:
    if not any(p.search(paragraph) for p in _LEGALESE_PATTERNS):
        return False
    # Mixed paragraphs (legalese + real skill content) are kept — better to leave
    # the trailing fluff than to throw away a sentence with real skills in it.
    if find_skills(paragraph):
        return False
    return True


def clean_jd(text: str) -> tuple[str, dict]:
    """Return (cleaned_text, metadata).

    Metadata keys:
    - duplicates_removed: int
    - sections_dropped:   [str]   labels like 'Other Requirements (boilerplate)'
    - legalese_paragraphs_removed: int
    - original_chars / cleaned_chars
    - original_paragraphs / cleaned_paragraphs
    """
    paragraphs = _split_paragraphs(text)
    original_paragraphs = len(paragraphs)
    original_chars = len(text)

    # Pass 1: drop boilerplate sections + about-us-without-skills.
    kept_paragraphs: list[str] = []
    sections_dropped: list[str] = []
    drop_until_next_header = False
    pending_about_us: tuple[str, list[str]] | None = None  # (header_label, body_paras)

    def commit_pending_about_us():
        nonlocal pending_about_us
        if pending_about_us is None:
            return
        label, body = pending_about_us
        joined = "\n".join(body)
        # Only keep if the section has HARD skills — soft skills like "leadership"
        # or "writing" are too easy to trigger from perks like "Leadership Principles
        # sessions" or "Amazon writing skills sessions".
        if find_hard_skills(joined):
            kept_paragraphs.append(label)
            kept_paragraphs.extend(body)
        else:
            sections_dropped.append(f"{label} (about-us, no hard skills mentioned)")
        pending_about_us = None

    for para in paragraphs:
        lines = para.splitlines()
        first_line = lines[0] if lines else ""
        # Allow paragraphs that START with a header line followed by body content
        # without a blank line in between (e.g. "Other Requirements:\nAbility to meet...").
        if _is_header_line(first_line):
            header_text = first_line
            body_tail = "\n".join(lines[1:]).strip()
            header_norm = _normalize_for_match(first_line.rstrip(":"))
            commit_pending_about_us()
            if _header_matches(header_norm, _KEEP_HEADERS):
                drop_until_next_header = False
                kept_paragraphs.append(header_text)
                if body_tail:
                    kept_paragraphs.append(body_tail)
                continue
            if _header_matches(header_norm, _BOILERPLATE_HEADERS):
                sections_dropped.append(f"{first_line.strip()} (boilerplate)")
                drop_until_next_header = True
                continue
            if _header_matches(header_norm, _ABOUT_US_HEADERS):
                pending_about_us = (header_text, [body_tail] if body_tail else [])
                drop_until_next_header = False
                continue
            # Neutral header — keep header + body
            drop_until_next_header = False
            kept_paragraphs.append(header_text)
            if body_tail:
                kept_paragraphs.append(body_tail)
            continue

        if drop_until_next_header:
            continue
        if pending_about_us is not None:
            pending_about_us[1].append(para)
            continue
        kept_paragraphs.append(para)

    commit_pending_about_us()

    # Pass 2: drop legalese paragraphs.
    legalese_removed = 0
    after_legalese: list[str] = []
    for para in kept_paragraphs:
        if _is_legalese(para):
            legalese_removed += 1
            continue
        after_legalese.append(para)

    # Pass 3: dedupe (exact, near-duplicate via Jaccard, AND subset-duplicate
    # — when one paragraph's tokens are mostly contained in another, keep the
    # LONGER / more-informative one).
    duplicates_removed = 0
    deduped: list[str] = []
    seen_bags: list[set[str]] = []
    seen_norms: set[str] = set()
    for para in after_legalese:
        norm = _normalize_for_match(para)
        if norm in seen_norms:
            duplicates_removed += 1
            continue
        bag = _bag(para)
        is_dup = False
        replace_idx = -1
        for i, prev in enumerate(seen_bags):
            if len(bag) < 5 or len(prev) < 5:
                continue
            jaccard = len(bag & prev) / len(bag | prev)
            if jaccard >= 0.9:
                is_dup = True
                break
            smaller = min(len(bag), len(prev))
            containment = len(bag & prev) / smaller
            if containment >= 0.9 and smaller >= 8:
                if len(bag) > len(prev):
                    replace_idx = i  # this para dominates prev — replace
                else:
                    is_dup = True  # prev dominates this — drop this
                break
        if is_dup:
            duplicates_removed += 1
            continue
        if replace_idx >= 0:
            old = deduped[replace_idx]
            deduped[replace_idx] = para
            seen_bags[replace_idx] = bag
            seen_norms.discard(_normalize_for_match(old))
            seen_norms.add(norm)
            duplicates_removed += 1
            continue
        deduped.append(para)
        seen_norms.add(norm)
        seen_bags.append(bag)

    cleaned_text = "\n\n".join(deduped).strip() + ("\n" if deduped else "")
    return cleaned_text, {
        "duplicates_removed": duplicates_removed,
        "sections_dropped": sections_dropped,
        "legalese_paragraphs_removed": legalese_removed,
        "original_chars": original_chars,
        "cleaned_chars": len(cleaned_text),
        "original_paragraphs": original_paragraphs,
        "cleaned_paragraphs": len(deduped),
    }
