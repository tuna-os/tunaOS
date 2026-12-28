---
symptom: "`Unit Tests` red on `tests/test_a_job_budget_covers_its_own_steps.py[iso-e2e.yml:e2e]`: \"job timeout 90 tops out at 90 minutes but its steps declare 100\""
area: "installer"
legacy_row: 177
---

# `Unit Tests` red on `tests/test_a_job_budget_covers_its_own_steps.py[iso-e2e.yml:e2e]` …

**Symptom:** `Unit Tests` red on `tests/test_a_job_budget_covers_its_own_steps.py[iso-e2e.yml:e2e]`: "job timeout 90 tops out at 90 minutes but its steps declare 100"

**Measured cause:** The live-media preflight step (#4904) added 15 minutes of step budget to a job capped at 90 (60 build + 15 preflight + 20 readiness + 5 tail = 100).

**Fix:** Raise the job `timeout-minutes` to 100, so a step limit fires before the job is cancelled. Run `python3 -m pytest tests/test_a_job_budget_covers_its_own_steps.py`.
