---
symptom: "A Matrix Status refresh turns **every cell of one unchanged variant** from ✅ to ⬜, and the composite drops by 16. The provenance names a run about ten runs back (skipjack from 35351369196, 2026-09-18, in the 08:10 refresh of 2026-09-25; albacore from 35429236550, 2026-09-19, in the next one). The next refresh reads the variant correctly again, and the job log has no warning"
area: "general"
legacy_row: 54
---

# A Matrix Status refresh turns every cell of one unchanged variant from ✅ to ⬜, and the …

**Symptom:** A Matrix Status refresh turns **every cell of one unchanged variant** from ✅ to ⬜, and the composite drops by 16. The provenance names a run about ten runs back (skipjack from 35351369196, 2026-09-18, in the 08:10 refresh of 2026-09-25; albacore from 35429236550, 2026-09-19, in the next one). The next refresh reads the variant correctly again, and the job log has no warning

**Root cause:** **`build_stage_results` scored the variant from a page of runs that did not start at the newest.** None of the nine newer runs contributed, and the old run fell outside the 2-day freshness SLA. The fallback was the 11th run on main, so it cannot be in a correct first page of 10

**Fix:** `main_runs()` checks each `gh run list` page against the workflow's newest run on main, read with its own API call. It fetches again when that run is missing, and after three stale answers the refresh fails instead of publishing. A completed run whose `run view` has no jobs also fails the refresh instead of being skipped. If a refresh fails with `never contained the newest run`, re-run it. Regression test: `tests/regressions/test_issue_2709_*` (tunaOS#2709)
