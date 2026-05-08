"""EZ-Jobs — Streamlit UI.

Analyses your CV against a job description and produces a Markdown brief
you paste into Claude Code (in a separate workspace folder you control)
to do the actual rewriting. No API key, no LLM call from this app.

Run:
    streamlit run app.py
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import streamlit as st

from briefer import brief_basename, build_brief
from jd_analyzer import analyze_jd
from jd_cleaner import clean_jd
from parser import parse_cv
from scorer import score

st.set_page_config(page_title="EZ-Jobs", page_icon="📄", layout="wide")


def _score_color(value: int) -> str:
    if value >= 85:
        return "#16a34a"
    if value >= 70:
        return "#84cc16"
    if value >= 50:
        return "#f59e0b"
    return "#ef4444"


def _score_card(label: str, value: int):
    color = _score_color(value)
    st.markdown(
        f"""
        <div style="border:1px solid #eee;border-radius:10px;padding:12px 14px;background:#fafafa">
          <div style="font-size:0.85rem;color:#444">{label}</div>
          <div style="font-size:1.9rem;font-weight:700;color:{color};line-height:1.1">
            {value}<span style='font-size:1rem;color:#888'>/100</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _parse_uploaded(uploaded) -> dict:
    """Write the upload to a temp file just long enough to parse it, then delete it.

    Privacy: the user's CV never persists outside RAM after this returns.
    """
    suffix = Path(uploaded.name).suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(uploaded.read())
        tmp.flush()
        tmp.close()
        return parse_cv(tmp.name)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def _bullet_list(items: list[str], empty: str = "—") -> str:
    if not items:
        return f"<div style='color:#888'>{empty}</div>"
    return "<ul style='margin:4px 0 0 16px;padding:0'>" + "".join(
        f"<li style='margin-bottom:2px'>{item}</li>" for item in items
    ) + "</ul>"


def sidebar():
    st.sidebar.title("EZ-Jobs")
    st.sidebar.caption(
        "Analyse your CV vs. a job description and get a brief you paste into Claude Code "
        "(in your own workspace folder) to do the rewriting."
    )
    st.sidebar.markdown("---")
    st.sidebar.markdown(
        "**Workflow**\n\n"
        "1. Upload CV + paste JD\n"
        "2. Read the score & gaps\n"
        "3. **Generate brief**\n"
        "4. Download `brief_…md`\n"
        "5. Drop it next to your CV in your Claude Code folder\n"
        "6. Paste the prompt at the bottom of the brief\n"
    )
    st.sidebar.markdown("---")
    if st.sidebar.button("Reset session", use_container_width=True):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()


def render_inputs():
    st.markdown("### 1 · Upload your CV and paste the JD")
    col_a, col_b = st.columns(2)
    with col_a:
        uploaded = st.file_uploader("Current CV", type=["docx", "pdf"], key="cv_upload")
        if uploaded:
            st.caption(f"Loaded: **{uploaded.name}** ({uploaded.size // 1024} KB)")
    with col_b:
        jd_text = st.text_area(
            "Job description",
            height=260,
            key="jd_text",
            placeholder="Paste the full job description here…",
        )
    return uploaded, jd_text


def render_score_panel(report):
    cols = st.columns(5)
    labels = [
        ("Overall", "overall"),
        ("Keywords", "keyword_match"),
        ("Skills", "skills_coverage"),
        ("Format", "format_quality"),
        ("Bullets", "bullet_quality"),
    ]
    for col, (label, attr) in zip(cols, labels):
        with col:
            _score_card(label, getattr(report, attr))


def render_gaps(report):
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("**Missing required skills**")
        st.markdown(_bullet_list(report.missing_required_skills, "All present ✓"), unsafe_allow_html=True)
    with col2:
        st.markdown("**Missing top keywords**")
        st.markdown(_bullet_list(report.missing_keywords[:10], "All present ✓"), unsafe_allow_html=True)
    with col3:
        st.markdown("**Structural issues**")
        st.markdown(_bullet_list(report.structural_issues, "None"), unsafe_allow_html=True)
    if report.weak_bullets:
        with st.expander(f"Weak bullets the brief will flag ({len(report.weak_bullets)})"):
            for b in report.weak_bullets:
                st.markdown(f"- {b}")


def render_jd_cleanup_panel(meta: dict, cleaned_text: str):
    dups = meta.get("duplicates_removed", 0)
    sections = meta.get("sections_dropped", []) or []
    legalese = meta.get("legalese_paragraphs_removed", 0)
    o_chars = meta.get("original_chars", 0)
    c_chars = meta.get("cleaned_chars", 0)

    if dups == 0 and not sections and legalese == 0:
        return  # nothing to show — JD was already clean

    saved = max(0, o_chars - c_chars)
    pct = int((saved / o_chars) * 100) if o_chars else 0
    headline = (
        f"Cleaned the JD before analysis — removed {dups} duplicate paragraph(s), "
        f"{len(sections)} boilerplate section(s), {legalese} legalese paragraph(s) "
        f"({saved} chars / {pct}%)."
    )
    with st.expander("JD cleaning summary", expanded=False):
        st.write(headline)
        if sections:
            st.markdown("**Sections dropped:**")
            for s in sections:
                st.markdown(f"- {s}")
        st.caption(
            "If anything important was dropped, paste a manually-trimmed JD instead. "
            "The cleaner does not invent or invert anything — only removes noise."
        )
        with st.expander("Cleaned JD text the analyzer used", expanded=False):
            st.code(cleaned_text or "(empty)", language="markdown")


def main():
    sidebar()
    st.title("EZ-Jobs · CV-to-JD analyser")
    st.caption("Free, local, no API key. Hands off the actual rewriting to Claude Code.")

    uploaded, jd_text = render_inputs()
    can_score = bool(uploaded and jd_text and jd_text.strip())

    if not can_score:
        st.info("Upload a CV (DOCX or PDF) and paste a job description to begin.")
        return

    if "cv" not in st.session_state or st.session_state.get("cv_name") != uploaded.name:
        with st.spinner("Parsing CV…"):
            st.session_state["cv"] = _parse_uploaded(uploaded)
            st.session_state["cv_name"] = uploaded.name

    cv = st.session_state["cv"]
    cleaned_jd_text, cleanup_meta = clean_jd(jd_text)
    jd = analyze_jd(cleaned_jd_text)
    report = score(cv, jd)

    render_jd_cleanup_panel(cleanup_meta, cleaned_jd_text)

    st.markdown("### 2 · ATS score")
    render_score_panel(report)
    if report.notes:
        st.caption(" · ".join(report.notes))

    with st.expander("Score breakdown — what's missing", expanded=False):
        render_gaps(report)

    st.markdown("### 3 · Generate the rewrite brief")
    if st.button("Generate brief", type="primary", use_container_width=True):
        with st.spinner("Building brief…"):
            brief_md = build_brief(cv, jd, report, cv_filename=uploaded.name)
            basename = brief_basename(jd)
            st.session_state["brief_md"] = brief_md
            st.session_state["brief_filename"] = f"{basename}.md"

    if "brief_md" in st.session_state:
        st.markdown("### 4 · Your brief")
        st.success(
            "Drop this file next to a copy of your CV in any folder, then run "
            "`claude` in that folder and paste the prompt at the bottom of the brief."
        )
        col_a, col_b = st.columns([1, 1])
        with col_a:
            st.download_button(
                "Download brief.md",
                data=st.session_state["brief_md"],
                file_name=st.session_state["brief_filename"],
                mime="text/markdown",
                use_container_width=True,
                type="primary",
            )
        with col_b:
            st.caption(
                f"Filename includes role + timestamp so multiple briefs in one folder won't collide: "
                f"`{st.session_state['brief_filename']}`"
            )
        with st.expander("Preview the brief", expanded=True):
            st.markdown(st.session_state["brief_md"])
        with st.expander("Raw markdown (copy this if you don't want to download)"):
            st.code(st.session_state["brief_md"], language="markdown")


if __name__ == "__main__":
    main()
