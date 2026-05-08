"""CV parser: DOCX/PDF -> structured dict.

Output schema:
{
    "contact": {"name": str, "email": str, "phone": str, "links": [str]},
    "summary": str,
    "experience": [{"company": str, "role": str, "dates": str, "bullets": [str]}],
    "education": [{"institution": str, "degree": str, "dates": str, "details": [str]}],
    "skills": [str],
    "projects": [{"name": str, "bullets": [str]}],
    "extras": {section_name: [lines]},
    "_meta": {"source": str, "warnings": [str]},
}
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pdfplumber
from docx import Document

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(\+?\d{1,3}[\s\-.]?)?\(?\d{2,4}\)?[\s\-.]?\d{3,4}[\s\-.]?\d{3,4}")
URL_RE = re.compile(r"(https?://\S+|www\.\S+|linkedin\.com/\S+|github\.com/\S+)", re.I)

SECTION_ALIASES = {
    "summary": {"summary", "professional summary", "profile", "objective", "about"},
    "experience": {"experience", "work experience", "professional experience",
                   "employment", "employment history", "internships"},
    "education": {"education", "academic background", "qualifications"},
    "skills": {"skills", "technical skills", "core competencies", "technologies",
               "tech stack"},
    "projects": {"projects", "personal projects", "academic projects",
                 "side projects", "selected projects"},
}

KNOWN_SECTIONS = {alias for aliases in SECTION_ALIASES.values() for alias in aliases}

DATE_TOKEN = re.compile(
    r"\b("
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
    r"|\d{4}|\d{1,2}/\d{2,4}|present|current|now"
    r")\b",
    re.I,
)


def parse_cv(file_path: str) -> dict:
    p = Path(file_path)
    if p.suffix.lower() == ".docx":
        return _parse_docx(p)
    if p.suffix.lower() == ".pdf":
        return _parse_pdf(p)
    raise ValueError(f"Unsupported CV format: {p.suffix}. Use .docx or .pdf")


def _empty_cv(source: str) -> dict:
    return {
        "contact": {"name": "", "email": "", "phone": "", "links": []},
        "summary": "",
        "experience": [],
        "education": [],
        "skills": [],
        "projects": [],
        "extras": {},
        "_meta": {"source": source, "warnings": []},
    }


def _classify_heading(line: str) -> str | None:
    norm = line.strip().rstrip(":").lower()
    if not norm or len(norm) > 60:
        return None
    for canonical, aliases in SECTION_ALIASES.items():
        if norm in aliases:
            return canonical
    return None


def _looks_like_heading(line: str, is_bold: bool = False) -> bool:
    """Heuristic for whether a line is a section heading."""
    s = line.strip()
    if not s or len(s) > 60:
        return False
    if _classify_heading(s) is not None:
        return True
    if is_bold and len(s.split()) <= 5:
        return True
    if s == s.upper() and len(s.split()) <= 6 and any(c.isalpha() for c in s):
        return True
    return False


def _is_bullet(line: str) -> bool:
    return bool(re.match(r"^\s*[\-\*•●◦▪‣⁃·]+\s+", line))


def _strip_bullet(line: str) -> str:
    return re.sub(r"^\s*[\-\*•●◦▪‣⁃·]+\s+", "", line).strip()


def _extract_contact(lines: list[str]) -> dict:
    contact = {"name": "", "email": "", "phone": "", "links": []}
    head = "\n".join(lines[:8])

    if (m := EMAIL_RE.search(head)):
        contact["email"] = m.group(0)
    if (m := PHONE_RE.search(head)):
        contact["phone"] = m.group(0).strip()
    contact["links"] = list(dict.fromkeys(URL_RE.findall(head)))
    contact["links"] = [l[0] if isinstance(l, tuple) else l for l in contact["links"]]

    for line in lines[:5]:
        s = line.strip()
        if not s:
            continue
        if EMAIL_RE.search(s) or PHONE_RE.search(s) or URL_RE.search(s):
            continue
        if 1 <= len(s.split()) <= 6 and any(c.isalpha() for c in s):
            contact["name"] = s
            break
    return contact


def _split_into_sections(lines: list[str], bold_flags: list[bool] | None = None) -> dict[str, list[str]]:
    """Group lines under their nearest preceding section heading."""
    if bold_flags is None:
        bold_flags = [False] * len(lines)

    sections: dict[str, list[str]] = {"_preamble": []}
    current = "_preamble"
    for line, is_bold in zip(lines, bold_flags):
        s = line.rstrip()
        if not s.strip():
            sections.setdefault(current, []).append("")
            continue
        canonical = _classify_heading(s)
        if canonical is not None:
            current = canonical
            sections.setdefault(current, [])
            continue
        if _looks_like_heading(s, is_bold):
            current = s.strip().rstrip(":").lower()
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(s)
    return sections


def _parse_experience_block(block: list[str]) -> list[dict]:
    """Group consecutive lines into experience entries.

    Heuristic: an entry starts when we see a non-bullet line that contains a
    date token. Subsequent bullets attach to the most recent entry.
    """
    entries: list[dict] = []
    current: dict | None = None
    pending_header_lines: list[str] = []

    def flush_header():
        nonlocal current, pending_header_lines
        if not pending_header_lines:
            return
        header_text = " | ".join(l.strip() for l in pending_header_lines if l.strip())
        dates_match = DATE_TOKEN.findall(header_text)
        dates = ""
        if dates_match:
            spans = [m for m in DATE_TOKEN.finditer(header_text)]
            if spans:
                first, last = spans[0].start(), spans[-1].end()
                dates = header_text[first:last].strip(" |-,")
        rest = header_text
        if dates:
            rest = header_text.replace(dates, "").strip(" |-,")
        parts = [p.strip() for p in re.split(r"\s+\|\s+|\s+–\s+|\s+-\s+|,\s+", rest) if p.strip()]
        company = parts[0] if parts else ""
        role = parts[1] if len(parts) > 1 else ""
        if role and not company:
            company, role = role, company
        current = {"company": company, "role": role, "dates": dates, "bullets": []}
        entries.append(current)
        pending_header_lines = []

    for line in block:
        if not line.strip():
            continue
        if _is_bullet(line):
            if current is None:
                flush_header()
            if current is None:
                current = {"company": "", "role": "", "dates": "", "bullets": []}
                entries.append(current)
            current["bullets"].append(_strip_bullet(line))
        else:
            if current is not None and pending_header_lines == []:
                pending_header_lines.append(line)
                flush_header()
            else:
                pending_header_lines.append(line)
                if DATE_TOKEN.search(line):
                    flush_header()
    flush_header()
    return [e for e in entries if e.get("company") or e.get("role") or e["bullets"]]


def _parse_education_block(block: list[str]) -> list[dict]:
    entries: list[dict] = []
    buf: list[str] = []

    def flush():
        nonlocal buf
        if not buf:
            return
        text = " | ".join(b.strip() for b in buf if b.strip())
        dates_spans = list(DATE_TOKEN.finditer(text))
        dates = ""
        if dates_spans:
            dates = text[dates_spans[0].start():dates_spans[-1].end()].strip(" |-,")
        rest = text.replace(dates, "").strip(" |-,") if dates else text
        parts = [p.strip() for p in re.split(r"\s+\|\s+|\s+–\s+|\s+-\s+|,\s+", rest) if p.strip()]
        institution = parts[0] if parts else ""
        degree = parts[1] if len(parts) > 1 else ""
        details = [_strip_bullet(b) for b in buf if _is_bullet(b)]
        entries.append({
            "institution": institution,
            "degree": degree,
            "dates": dates,
            "details": details,
        })
        buf = []

    for line in block:
        if not line.strip():
            flush()
            continue
        buf.append(line)
    flush()
    return [e for e in entries if any(e.values())]


def _parse_skills_block(block: list[str]) -> list[str]:
    text = " ".join(l.strip() for l in block if l.strip())
    parts = re.split(r"[,;|•●\n]+", text)
    cleaned = []
    for p in parts:
        s = re.sub(r"^[A-Za-z ]+:\s*", "", p).strip()
        if s and 1 <= len(s.split()) <= 6:
            cleaned.append(s)
    seen, result = set(), []
    for s in cleaned:
        k = s.lower()
        if k not in seen:
            seen.add(k)
            result.append(s)
    return result


def _parse_projects_block(block: list[str]) -> list[dict]:
    projects: list[dict] = []
    current: dict | None = None
    for line in block:
        if not line.strip():
            continue
        if _is_bullet(line):
            if current is None:
                current = {"name": "", "bullets": []}
                projects.append(current)
            current["bullets"].append(_strip_bullet(line))
        else:
            current = {"name": line.strip(), "bullets": []}
            projects.append(current)
    return [p for p in projects if p["name"] or p["bullets"]]


def _build_cv_from_sections(
    sections: dict[str, list[str]],
    all_lines: list[str],
    source: str,
    warnings: list[str],
) -> dict:
    cv = _empty_cv(source)
    cv["_meta"]["warnings"] = warnings
    cv["contact"] = _extract_contact(all_lines)
    if sections.get("summary"):
        cv["summary"] = " ".join(l.strip() for l in sections["summary"] if l.strip())
    if sections.get("experience"):
        cv["experience"] = _parse_experience_block(sections["experience"])
    if sections.get("education"):
        cv["education"] = _parse_education_block(sections["education"])
    if sections.get("skills"):
        cv["skills"] = _parse_skills_block(sections["skills"])
    if sections.get("projects"):
        cv["projects"] = _parse_projects_block(sections["projects"])

    handled = {"_preamble", "summary", "experience", "education", "skills", "projects"}
    for name, block in sections.items():
        if name in handled:
            continue
        kept = [l.strip() for l in block if l.strip()]
        if kept:
            cv["extras"][name] = kept
    return cv


def _docx_page_count(path: Path) -> int | None:
    """Read the page count Word last wrote into docProps/app.xml.

    Returns None if the property is missing — common when the DOCX was
    created by python-docx (or another tool) and never opened in Word.
    """
    try:
        with zipfile.ZipFile(str(path)) as z:
            with z.open("docProps/app.xml") as f:
                root = ET.parse(f).getroot()
        ns = {"ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"}
        elem = root.find("ep:Pages", ns)
        if elem is not None and elem.text and elem.text.strip().isdigit():
            n = int(elem.text)
            return n if n > 0 else None
    except (KeyError, zipfile.BadZipFile, ET.ParseError, OSError):
        return None
    return None


def _parse_docx(path: Path) -> dict:
    doc = Document(str(path))
    lines: list[str] = []
    bold_flags: list[bool] = []
    for para in doc.paragraphs:
        text = para.text
        is_heading = (para.style and para.style.name and "Heading" in para.style.name)
        is_bold = any(run.bold for run in para.runs if run.text.strip())
        lines.append(text)
        bold_flags.append(bool(is_heading or is_bold))

    warnings: list[str] = []
    if doc.tables:
        warnings.append(
            f"Source DOCX contains {len(doc.tables)} table(s). Tables can confuse ATS parsers; "
            "the optimized output will be table-free."
        )

    sections = _split_into_sections(lines, bold_flags)
    cv = _build_cv_from_sections(sections, lines, source=str(path), warnings=warnings)
    cv["_meta"]["source_pages"] = _docx_page_count(path)
    return cv


def _parse_pdf(path: Path) -> dict:
    lines: list[str] = []
    warnings: list[str] = []
    page_count: int = 0
    with pdfplumber.open(str(path)) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            words = page.extract_words(use_text_flow=True) or []
            if words:
                xs = [w["x0"] for w in words]
                width = page.width or 1
                left_count = sum(1 for x in xs if x < width / 2)
                right_count = len(xs) - left_count
                if left_count > 5 and right_count > 5 and 0.3 < right_count / max(1, left_count + right_count) < 0.7:
                    warnings.append(
                        "Multi-column layout detected in source PDF. Text order may be jumbled; "
                        "consider re-uploading a single-column DOCX for cleaner parsing."
                    )
            text = page.extract_text() or ""
            lines.extend(text.splitlines())

    bold_flags = [False] * len(lines)
    sections = _split_into_sections(lines, bold_flags)
    cv = _build_cv_from_sections(sections, lines, source=str(path), warnings=list(dict.fromkeys(warnings)))
    cv["_meta"]["source_pages"] = page_count or None
    return cv


def cv_to_text(cv: dict) -> str:
    """Flatten a parsed CV back to plain text — used by the scorer for keyword search."""
    parts: list[str] = []
    c = cv["contact"]
    parts.append(" ".join(filter(None, [c.get("name"), c.get("email"), c.get("phone")])))
    parts.extend(c.get("links", []))
    if cv.get("summary"):
        parts.append(cv["summary"])
    for exp in cv.get("experience", []):
        parts.append(" ".join(filter(None, [exp.get("company"), exp.get("role"), exp.get("dates")])))
        parts.extend(exp.get("bullets", []))
    for edu in cv.get("education", []):
        parts.append(" ".join(filter(None, [edu.get("institution"), edu.get("degree"), edu.get("dates")])))
        parts.extend(edu.get("details", []))
    parts.extend(cv.get("skills", []))
    for proj in cv.get("projects", []):
        parts.append(proj.get("name", ""))
        parts.extend(proj.get("bullets", []))
    for lines in cv.get("extras", {}).values():
        parts.extend(lines)
    return "\n".join(p for p in parts if p)


def all_bullets(cv: dict) -> list[str]:
    bullets: list[str] = []
    for exp in cv.get("experience", []):
        bullets.extend(exp.get("bullets", []))
    for proj in cv.get("projects", []):
        bullets.extend(proj.get("bullets", []))
    for edu in cv.get("education", []):
        bullets.extend(edu.get("details", []))
    return bullets
