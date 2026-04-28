# EZ-Jobs

A JD-aware CV tailoring tool. Paste a job description, upload your CV, and get back a single-column, ATS-safe DOCX + PDF rewritten for that specific role — in about 30 seconds.

I built this after spending months applying to internships and not getting shortlisted for interviews. After enough rejections it stopped feeling like a content problem and started feeling like a *parsing* problem: most companies use ATS software that pre-filters CVs based on keyword matches, and a fancy two-column resume template can quietly tank that match score before a human ever sees it.

This tool fixes both halves of the problem. It scores your current CV against a JD on keyword overlap, skills coverage, format quality, and bullet quality — then rewrites the bullets and re-orders the sections to address the gaps without inventing experience you don't have.

## How it works

```
CV (DOCX/PDF)  +  Job Description
        │
        ▼
   parse → analyze JD → ATS score (rules)
        │
        ▼
   LLM rewrite (Claude) — keywords injected, bullets sharpened, no fabrication
        │
        ▼
   re-score → render single-column DOCX → convert to PDF
```

- **Deterministic scoring** so you can see exactly *why* a number went up — keyword match (40%), skills coverage (30%), format (15%), bullet quality (15%).
- **LLM rewriting** with strict no-fabrication rules in the system prompt. Required skills you don't have are surfaced as "unsupported" instead of being silently invented.
- **Single-column ATS-safe output template** — no tables, no images, no headers/footers, standard fonts. The same template every time, regardless of how messy your input was.
- **Prompt caching** on the system prompt means re-running with the same JD on a tweaked CV is essentially free.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# edit .env and add your ANTHROPIC_API_KEY
streamlit run app.py
```

## Usage

1. Upload your current CV (DOCX preferred — PDF works but parses messier).
2. Paste the full job description.
3. Look at the current score. The score breakdown shows missing skills, missing keywords, and weak bullets.
4. Click **Optimize CV with Claude**.
5. Review the side-by-side bullet diffs and the "Why these changes?" panel.
6. Download DOCX (and PDF if you have Word installed).
7. **Read every bullet before sending.** The LLM is instructed not to fabricate, but you're the source of truth for your own experience.

## What it deliberately does not do

- Apply for jobs on your behalf or scrape job boards.
- Generate cover letters (planned).
- Track which CVs were sent where (planned).
- Promise interviews. The score is a heuristic against common ATS behavior — not a contract.

## Tech

Python 3.11+, Streamlit, python-docx, pdfplumber, scikit-learn, Anthropic SDK, docx2pdf.

## License

MIT
