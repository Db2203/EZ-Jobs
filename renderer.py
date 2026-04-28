"""Render an optimized CV dict to ATS-friendly DOCX (and convert to PDF).

Hard rules for the output format (these are what most ATS parsers prefer):
- Single column, no tables, no text boxes, no images, no headers/footers.
- Standard fonts only (Calibri).
- Standard section names: Summary, Skills, Experience, Projects, Education.
- Plain bullet character (•).
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

FONT_NAME = "Calibri"
NAME_SIZE = 18
HEADING_SIZE = 12
BODY_SIZE = 11

DEFAULT_ORDER = ["summary", "skills", "experience", "projects", "education"]
SECTION_TITLES = {
    "summary": "Summary",
    "skills": "Skills",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
}


def _set_run(run, *, size: int, bold: bool = False, color: tuple[int, int, int] = (30, 30, 30)):
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*color)


def _add_name(doc, name: str):
    if not name:
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(name)
    _set_run(run, size=NAME_SIZE, bold=True, color=(20, 20, 20))


def _add_contact_line(doc, contact: dict):
    parts = []
    if contact.get("email"):
        parts.append(contact["email"])
    if contact.get("phone"):
        parts.append(contact["phone"])
    for link in contact.get("links", [])[:3]:
        parts.append(link)
    if not parts:
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run("  |  ".join(parts))
    _set_run(run, size=BODY_SIZE, color=(60, 60, 60))


def _add_section_heading(doc, title: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(title.upper())
    _set_run(run, size=HEADING_SIZE, bold=True, color=(40, 40, 40))
    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(0)
    rule.paragraph_format.space_after = Pt(4)
    run = rule.add_run("─" * 60)
    _set_run(run, size=8, color=(160, 160, 160))


def _add_body(doc, text: str, *, bold: bool = False, size: int = BODY_SIZE):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(text)
    _set_run(run, size=size, bold=bold)
    return p


def _add_bullet(doc, text: str):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.left_indent = Pt(14)
    for run in p.runs:
        _set_run(run, size=BODY_SIZE)
    if not p.runs:
        run = p.add_run(text)
        _set_run(run, size=BODY_SIZE)
    else:
        for run in p.runs:
            run.text = text
            _set_run(run, size=BODY_SIZE)
            break


def _render_summary(doc, cv: dict):
    text = (cv.get("summary") or "").strip()
    if not text:
        return
    _add_section_heading(doc, SECTION_TITLES["summary"])
    _add_body(doc, text)


def _render_skills(doc, cv: dict):
    skills = cv.get("skills") or []
    if not skills:
        return
    _add_section_heading(doc, SECTION_TITLES["skills"])
    _add_body(doc, ", ".join(s.strip() for s in skills if s and s.strip()))


def _render_experience(doc, cv: dict):
    exp = cv.get("experience") or []
    if not exp:
        return
    _add_section_heading(doc, SECTION_TITLES["experience"])
    for entry in exp:
        company = (entry.get("company") or "").strip()
        role = (entry.get("role") or "").strip()
        dates = (entry.get("dates") or "").strip()
        header = " — ".join(p for p in [company, role] if p) or role or company
        if header:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(header)
            _set_run(run, size=BODY_SIZE, bold=True)
            if dates:
                run = p.add_run(f"   {dates}")
                _set_run(run, size=BODY_SIZE - 1, color=(110, 110, 110))
        for bullet in entry.get("bullets", []):
            if bullet.strip():
                _add_bullet(doc, bullet.strip())


def _render_projects(doc, cv: dict):
    projects = cv.get("projects") or []
    if not projects:
        return
    _add_section_heading(doc, SECTION_TITLES["projects"])
    for proj in projects:
        name = (proj.get("name") or "").strip()
        if name:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(name)
            _set_run(run, size=BODY_SIZE, bold=True)
        for bullet in proj.get("bullets", []):
            if bullet.strip():
                _add_bullet(doc, bullet.strip())


def _render_education(doc, cv: dict):
    edu = cv.get("education") or []
    if not edu:
        return
    _add_section_heading(doc, SECTION_TITLES["education"])
    for entry in edu:
        institution = (entry.get("institution") or "").strip()
        degree = (entry.get("degree") or "").strip()
        dates = (entry.get("dates") or "").strip()
        header = " — ".join(p for p in [institution, degree] if p) or institution or degree
        if header:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(header)
            _set_run(run, size=BODY_SIZE, bold=True)
            if dates:
                run = p.add_run(f"   {dates}")
                _set_run(run, size=BODY_SIZE - 1, color=(110, 110, 110))
        for detail in entry.get("details", []):
            if detail.strip():
                _add_bullet(doc, detail.strip())


SECTION_RENDERERS = {
    "summary": _render_summary,
    "skills": _render_skills,
    "experience": _render_experience,
    "projects": _render_projects,
    "education": _render_education,
}


def render_docx(cv: dict, output_path: str | Path) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    for section in doc.sections:
        section.top_margin = Pt(36)
        section.bottom_margin = Pt(36)
        section.left_margin = Pt(54)
        section.right_margin = Pt(54)

    style = doc.styles["Normal"]
    style.font.name = FONT_NAME
    style.font.size = Pt(BODY_SIZE)

    contact = cv.get("contact", {}) or {}
    _add_name(doc, contact.get("name", ""))
    _add_contact_line(doc, contact)

    order = cv.get("_meta", {}).get("section_order") or DEFAULT_ORDER
    seen: set[str] = set()
    for section in order:
        if section in SECTION_RENDERERS and section not in seen:
            SECTION_RENDERERS[section](doc, cv)
            seen.add(section)
    for section in DEFAULT_ORDER:
        if section not in seen:
            SECTION_RENDERERS[section](doc, cv)

    doc.save(str(out))
    return out


def render_pdf(docx_path: str | Path, pdf_path: str | Path) -> Path:
    """Convert DOCX to PDF using docx2pdf (uses Microsoft Word on Windows)."""
    docx_path = Path(docx_path)
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    from docx2pdf import convert
    convert(str(docx_path), str(pdf_path))
    return pdf_path
