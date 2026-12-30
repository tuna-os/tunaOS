---
symptom: "Two open PRs that each add a row to docs/ci-troubleshooting/failure-catalog.md conflict with each other and with main"
area: "workflow"
---

# Two PRs that each add a failure-catalog row conflict

**Symptom:** Two open PRs that each add a row to docs/ci-troubleshooting/failure-catalog.md conflict with each other and with main (#5968).

**Measured cause:** The catalog was one 309 KB table, and `AGENTS.md` rule 6 told every PR that diagnoses something to add a row at the top. On 2026-12-22 (against 80d5a6bc), 88 of the last 424 non-merge commits since 2026-12-08 changed it (21%), and 19 of 58 open PRs changed it. A `git merge-tree` of the 26 open PRs that conflicted with `main` showed this file in 12 of them, and it was the only conflicting file in #5721, #5725, #5733, #5747 and #5758.

**Fix:** One file for each failure in `docs/ci-troubleshooting/failures/`. `failure-catalog.md` is a pointer, and the index is printed by `scripts/failure-catalog.py index`, never committed. `tests/test_failure_catalog_layout.py` merges two branches that each add a file, in both orders, with `git merge-tree`.
