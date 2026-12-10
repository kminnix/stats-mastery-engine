# AGENTS.md — stats-mastery-engine

## Project Context
- **App:** Procedural AP Statistics / MTH 245 practice, assessments, and FRQ grading platform (FastAPI, Jinja2, vanilla JS, Supabase).
- **Key Paths:** `main.py` (routes, `STATIC_VERSION`, step slicing, Coach endpoint), `app/engine/` (topic generators & FRQ grading), `app/static/` (`app.js`, `stats_grapher.js`, `style.css`), `app/templates/`, and `tests/`.

## Testing & Verification Rules for Antigravity
- **Run Targeted Pytest After Code Edits:** After changing Python engines, routes, or grading logic, run `.\venv\Scripts\python.exe -m pytest` on the relevant test file(s) (such as `tests/test_frq_ci_rubric.py`, `tests/test_frq_inference.py`, `tests/test_single_step_drills.py`, or `tests/test_classroom_e2e.py`) and report exact pass/fail results.
- **No Unrequested Full-Suite Loops:** Do not re-run the entire test suite repeatedly unless asked or needed to verify cross-module impact; keep test runs fast and targeted.
- **Bump `STATIC_VERSION`:** Increment `STATIC_VERSION` in `main.py` by 1 whenever `app/static/` or `app/templates/` changes so browser cache-busting updates cleanly.
- **Manual Browser Check Reminder:** When changing `/practice`, `/teacher`, or calculator/grapher UI, list the exact page and test action to verify in the browser (plus a `Ctrl + F5` hard refresh).
- **Minimal, Scoped Edits:** Modify only the files needed for the task; avoid unrequested rewrites or unrelated edits.
- **Protect `.env` and Git Checkpoints:** Never read or modify `.env` secrets, and never stage or delete `.git/refs/agents/` checkpoint directories.
- **Git Safety:** Preserve uncommitted changes; do not commit, reset, or delete files without explicit permission.
- **Database Safety:** Put schema changes in `supabase/migrations/`; do not apply migrations to a live database without approval. Preserve authorization and row-level security.
- **Statistical Correctness:** Add focused regression tests for grading and generator changes, including boundary cases. Keep randomized tests reproducible.
- **Frontend Verification:** Note affected pages and flows for browser checks when UI changes. Some classroom tests require Node.js; do not run unrequested test commands unless asked.
- **Privacy:** Do not send student responses, personal data, or credentials to external services without explicit approval.
- **Documentation:** Update `README.md` when behavior, setup, or migrations change.
- **Test Reporting:** When tests are run or requested, report any that could not be run and why, alongside pass/fail results.