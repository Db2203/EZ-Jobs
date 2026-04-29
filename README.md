# EZ-Jobs

A free, local CV-vs-JD analyser. Tells you exactly what's missing from your CV against a specific job description, then generates a Markdown brief you paste into Claude Code (in your own workspace folder) to do the rewriting and produce an ATS-safe DOCX.

I built this after spending months applying to internships and not getting shortlisted. Eventually I figured out a lot of those silent rejections were ATS — the keyword-matching software almost every mid-to-large company uses to pre-filter applications. Two-column templates parse as gibberish, missing keywords mean the score never crosses the threshold, and weak "responsible for…" bullets don't help either.

This tool focuses on the part you can fix in 30 seconds: the diagnosis. The rewriting itself is done by Claude Code, which I'm already paying for via my subscription, so the marginal cost per application is zero.

## How it works

```
┌──────────────────┐    ┌──────────────────┐
│  Your CV         │    │  Job Description │
│  (DOCX / PDF)    │    │  (pasted text)   │
└────────┬─────────┘    └────────┬─────────┘
         │                       │
         ▼                       ▼
   parse + analyze ─►  rules-based ATS score
                       (keywords / skills /
                        format / bullet quality)
                            │
                            ▼
                       brief_<role>_<ts>.md
                       (missing keywords, weak
                        bullets verbatim, hard
                        rules, ready-to-paste
                        Claude Code prompt)
                            │
   ─── (you take this brief into your own ───
       Claude Code workspace folder) ─────────►
                            │
                            ▼
                   Claude Code rewrites your
                   CV → ATS-safe DOCX
```

This repo only does the left half. Claude Code does the right half.

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

Four dependencies, no API keys, no Word required, no Python venv hacks.

## Usage

For each job you apply to:

1. **Run the app** — `streamlit run app.py`. Browser opens at `localhost:8501`.
2. **Upload your CV** (DOCX preferred over PDF — PDF parsing is messier especially for multi-column layouts).
3. **Paste the full JD** — copy the entire posting from LinkedIn / company site, including "Requirements" and "Nice to have" sections.
4. **Read the score panel** — overall, keyword overlap, skills coverage, format, bullet quality. The "Score breakdown" expander shows missing keywords, missing required skills, weak bullets verbatim.
5. **Click "Generate brief"** — appears below the score panel. Produces a `brief_<role>_<timestamp>.md` file (the timestamp keeps multiple briefs in the same folder from colliding).
6. **Download the brief** and drop it next to a copy of your CV in your Claude Code workspace folder. (I keep one folder for all my applications — the timestamped filenames keep things clean.)
7. **Open Claude Code** in that folder (`claude` in the terminal). Paste the prompt block from the bottom of the brief. Claude Code reads the brief, reads your CV, and produces a rewritten DOCX named `cv_<role>_<timestamp>.docx`.
8. **Read every rewritten bullet** before sending. The brief tells Claude Code never to fabricate, but you're the source of truth on your own life.
9. **Submit** the DOCX (or convert to PDF) to the application.

## What's in the brief

- Role, seniority, and current ATS score with category breakdown
- JD context: top responsibilities, required skills, preferred skills
- **Required skills split into "surface these — they're already in your CV" vs "honest gaps you don't have"** — so Claude Code never invents experience
- Top JD keywords missing from your CV
- Structural issues (no skills section, multi-column source, missing email, etc.)
- Every weak bullet quoted verbatim with a one-line rewriting hint
- Section ordering recommendation
- Hard rules Claude Code must follow (no fabrication, preserve dates/companies/titles, etc.)
- A ready-to-paste prompt at the end with the exact filenames the brief uses

## Privacy

Your CV contains personal info (name, email, phone, links) so the project is set up to keep all of it local:

- **No outbound API calls.** Nothing leaves your machine. The Streamlit server defaults to `localhost` only.
- **Uploaded CVs are parsed in a temp file that's deleted immediately after parsing.** Nothing persists in `Temp/` once the parse finishes.
- **`.gitignore` blocks every `*.docx`, `*.pdf`, `brief_*.md`, and `cv_*.docx`** anywhere in the repo, so you can't accidentally `git add .` your real CV. Use `samples/`, `output/`, or `workspace/` (also ignored) if you want a local-only spot to drop test files.
- **Keep your Claude Code workspace folder OUTSIDE this repo** (e.g. `~/Documents/Job-Applications/`). The brief is a regular file download — save it wherever you want.
- If you screenshot the app for a portfolio, mask the contact line.

## What it deliberately does not do

- Apply to jobs for you / scrape job boards
- Cover letters (planned)
- Track which CVs were sent where (planned)
- Promise interviews. The score is a heuristic against common ATS behavior — not a contract.

## Tech

Python 3.11+, Streamlit, python-docx, pdfplumber, scikit-learn. That's it.

## License

MIT
