---
description: Implement one task from docs/TASKS.md following the project rules
argument-hint: <task number>
---
You are implementing **Task $ARGUMENTS** from `docs/TASKS.md`.

1. Read `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/CASE_ANALYSIS.md`
   and `pa_review/models.py` before writing code.
2. Restate the task scope in 3–5 bullets and list the files you will create or change.
3. Implement only that task. Follow the coding and testing rules in CLAUDE.md.
4. Write the tests listed for the task. Run `.venv/bin/python -m pytest -q` and
   `.venv/bin/ruff check .` until both pass.
5. If you made a design decision not already covered, add an ADR to `docs/DECISIONS.md`.
6. Append an entry to `docs/PROGRESS.md`: task number, what was built, why
   (design choices in one line each), open points.
7. Add a `### Task $ARGUMENTS – <title>` section under "Notes by task" in
   `docs/INTERVIEW_PREP.md` with 3–6 bullets: key design choices and their
   trade-offs, patterns used, edge cases handled, and what you would improve
   with more time. Write them as talking points for a job interview.
8. Commit once with a Conventional Commit message that names the task
   (e.g. `feat(decision): criteria and decision engine (task 4)`). Do not push.
9. Finish with a short summary: files changed, test results, commit hash,
   and anything you noticed outside the task scope (do not fix it).
