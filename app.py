"""CV-ATS — Streamlit UI.

Run:
    streamlit run app.py
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from jd_analyzer import analyze_jd
from optimizer import DEFAULT_MODEL, FAST_MODEL, OptimizerError, optimize
from parser import parse_cv
from renderer import render_docx, render_pdf
from scorer import score

load_dotenv()

st.set_page_config(page_title="CV-ATS", page_icon="📄", layout="wide")


def _score_color(value: int) -> str:
    if value >= 85:
        return "#16a34a"
    if value >= 70:
        return "#84cc16"
    if value >= 50:
        return "#f59e0b"
    return "#ef4444"


def _score_card(label: str, value: int, sub: str = ""):
    color = _score_color(value)
    sub_html = f"<div style='font-size:0.78rem;color:#666;margin-top:2px'>{sub}</div>" if sub else ""
    st.markdown(
        f"""
        <div style="border:1px solid #eee;border-radius:10px;padding:12px 14px;background:#fafafa">
          <div style="font-size:0.85rem;color:#444">{label}</div>
          <div style="font-size:1.9rem;font-weight:700;color:{color};line-height:1.1">{value}<span style='font-size:1rem;color:#888'>/100</span></div>
          {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _delta_badge(before: int, after: int) -> str:
    diff = after - before
    if diff == 0:
        return f"<span style='color:#888'>±0</span>"
    arrow = "▲" if diff > 0 else "▼"
    color = "#16a34a" if diff > 0 else "#ef4444"
    return f"<span style='color:{color};font-weight:600'>{arrow} {abs(diff)}</span>"


def _save_uploaded(uploaded) -> Path:
    suffix = Path(uploaded.name).suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded.read())
    tmp.flush()
    tmp.close()
    return Path(tmp.name)


def _bullet_list(items: list[str], empty: str = "—") -> str:
    if not items:
        return f"<div style='color:#888'>{empty}</div>"
    return "<ul style='margin:4px 0 0 16px;padding:0'>" + "".join(
        f"<li style='margin-bottom:2px'>{item}</li>" for item in items
    ) + "</ul>"


def sidebar() -> tuple[str, bool]:
    st.sidebar.title("CV-ATS")
    st.sidebar.caption("Tailor your CV to a job description and ship a single-column ATS-safe PDF + DOCX.")

    api_present = bool(os.getenv("ANTHROPIC_API_KEY"))
    if api_present:
        st.sidebar.success("API key loaded ✓")
    else:
        st.sidebar.error("ANTHROPIC_API_KEY missing — add it to .env")

    model_choice = st.sidebar.radio(
        "Model",
        options=[DEFAULT_MODEL, FAST_MODEL],
        format_func=lambda m: "Sonnet (best quality)" if m == DEFAULT_MODEL else "Haiku (fast/cheap)",
        index=0,
    )
    make_pdf = st.sidebar.checkbox("Also export PDF", value=True,
                                   help="Uses Microsoft Word in the background. Uncheck if you don't have Word installed.")
    if st.sidebar.button("Reset session", use_container_width=True):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()
    st.sidebar.markdown("---")
    st.sidebar.caption("Tip: re-running with the same JD reuses the cached prompt — re-runs are cheap.")
    return model_choice, make_pdf


def render_inputs():
    st.markdown("### 1 · Upload your CV and paste the JD")
    col_a, col_b = st.columns(2)
    with col_a:
        uploaded = st.file_uploader("Current CV", type=["docx", "pdf"], key="cv_upload")
        if uploaded:
            st.caption(f"Loaded: **{uploaded.name}** ({uploaded.size // 1024} KB)")
    with col_b:
        jd_text = st.text_area("Job description", height=260, key="jd_text",
                               placeholder="Paste the full job description here…")
    return uploaded, jd_text


def render_score_panel(before, after=None):
    cols = st.columns(5)
    labels = [("Overall", "overall"), ("Keywords", "keyword_match"), ("Skills", "skills_coverage"),
              ("Format", "format_quality"), ("Bullets", "bullet_quality")]
    for col, (label, attr) in zip(cols, labels):
        with col:
            sub = ""
            if after is not None:
                sub = _delta_badge(getattr(before, attr), getattr(after, attr))
            value = getattr(after if after else before, attr)
            _score_card(label, value, sub=sub)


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
        with st.expander(f"Weak bullets the optimizer will rewrite ({len(report.weak_bullets)})"):
            for b in report.weak_bullets:
                st.markdown(f"- {b}")


def main():
    model, make_pdf = sidebar()
    st.title("CV-ATS · tailor your CV to any JD")

    uploaded, jd_text = render_inputs()
    can_score = bool(uploaded and jd_text and jd_text.strip())
    can_optimize = can_score and bool(os.getenv("ANTHROPIC_API_KEY"))

    if not can_score:
        st.info("Upload a CV (DOCX or PDF) and paste a job description to begin.")
        return

    if "cv" not in st.session_state or st.session_state.get("cv_name") != uploaded.name:
        with st.spinner("Parsing CV…"):
            tmp = _save_uploaded(uploaded)
            st.session_state["cv"] = parse_cv(str(tmp))
            st.session_state["cv_name"] = uploaded.name

    cv = st.session_state["cv"]
    jd = analyze_jd(jd_text)
    base_report = score(cv, jd)

    st.markdown("### 2 · Current ATS score")
    render_score_panel(base_report)
    if base_report.notes:
        st.caption(" · ".join(base_report.notes))

    with st.expander("Score breakdown — what's missing"):
        render_gaps(base_report)

    st.markdown("### 3 · Optimize")
    btn = st.button("Optimize CV with Claude", type="primary", disabled=not can_optimize, use_container_width=True)
    if not can_optimize and not os.getenv("ANTHROPIC_API_KEY"):
        st.warning("Set ANTHROPIC_API_KEY in .env to enable optimization.")

    if btn:
        try:
            with st.spinner("Rewriting CV…"):
                optimized, debug = optimize(cv, jd, base_report.to_dict(), model=model)
            st.session_state["optimized"] = optimized
            st.session_state["debug"] = debug
        except OptimizerError as e:
            st.error(str(e))
            return
        except Exception as e:
            st.error(f"Optimization failed: {e}")
            return

    if "optimized" in st.session_state:
        optimized = st.session_state["optimized"]
        new_report = score(optimized, jd)

        st.markdown("### 4 · After optimization")
        render_score_panel(base_report, new_report)
        delta = new_report.overall - base_report.overall
        if delta > 0:
            st.success(f"Overall score improved by {delta} points.")
        elif delta == 0:
            st.info("Overall score unchanged — your CV was already tightly aligned with the JD.")
        else:
            st.warning("Overall score dropped — try the other model or refine the JD text.")

        meta = optimized.get("_meta", {})
        if meta.get("changes_summary"):
            with st.expander("Why these changes?", expanded=True):
                for change in meta["changes_summary"]:
                    st.markdown(f"- {change}")
        if meta.get("unsupported_skills"):
            st.warning(
                "**Honest gaps the optimizer refused to fake** — consider building these before applying: "
                + ", ".join(meta["unsupported_skills"])
            )

        with st.expander("Side-by-side: bullets"):
            from parser import all_bullets
            before_bullets = all_bullets(cv)
            after_bullets = all_bullets(optimized)
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Before**")
                for b in before_bullets:
                    st.markdown(f"- {b}")
            with c2:
                st.markdown("**After**")
                for b in after_bullets:
                    st.markdown(f"- {b}")

        st.markdown("### 5 · Download")
        out_dir = Path("output")
        out_dir.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        role = (jd.get("role_title") or "tailored").lower().replace(" ", "_")[:30]
        docx_path = out_dir / f"cv_{role}_{stamp}.docx"
        render_docx(optimized, docx_path)

        col_a, col_b = st.columns(2)
        with col_a:
            with open(docx_path, "rb") as f:
                st.download_button("Download DOCX", f.read(), file_name=docx_path.name,
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                   use_container_width=True)
        with col_b:
            if make_pdf:
                pdf_path = docx_path.with_suffix(".pdf")
                try:
                    with st.spinner("Converting to PDF…"):
                        render_pdf(docx_path, pdf_path)
                    with open(pdf_path, "rb") as f:
                        st.download_button("Download PDF", f.read(), file_name=pdf_path.name,
                                           mime="application/pdf", use_container_width=True)
                except Exception as e:
                    st.error(f"PDF export failed (Word installed?). DOCX still works. Error: {e}")
            else:
                st.caption("PDF export disabled in sidebar.")

        with st.expander("API usage / debug"):
            st.json(st.session_state.get("debug", {}))


if __name__ == "__main__":
    main()
