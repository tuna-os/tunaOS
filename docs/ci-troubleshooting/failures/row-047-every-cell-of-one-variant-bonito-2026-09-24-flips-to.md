---
symptom: "Every cell of one variant (bonito, 2026-09-24) flips to builds ⬜ \"untested\" in `docs/matrix-provenance.json` with an empty `run` and `date`, while its sibling (bonito-rawhide) stays green and `Build Bonito` shows green Promote jobs"
area: "workflow"
legacy_row: 47
---

# Every cell of one variant (bonito, 2026-09-24) flips to builds ⬜ "untested" in …

**Symptom:** Every cell of one variant (bonito, 2026-09-24) flips to builds ⬜ "untested" in `docs/matrix-provenance.json` with an empty `run` and `date`, while its sibling (bonito-rawhide) stays green and `Build Bonito` shows green Promote jobs

**Root cause:** **A failed `gh` call was scored as "no runs".** `build_stage_results()` read `gh_json(... run list ...) or []` and `gh_json(... run view ...) or {}`; `gh_json` returns `None` after three failed attempts and discarded gh's stderr. So a transient API failure during the refresh (run 35990117734) produced exactly the shape of a variant that has never built, and the log said nothing. Measured: run 35881676275 (2026-09-23) promoted 16/16 bonito cells, and re-running the same code against it today scores 16/16. A failed `Attest SBOM` (Rekor 502) does not cause this — only `Promote`/`Gate` jobs are read.

**Fix:** `gh_json_required()` raises on a failed query in `build_stage_results()`, so the refresh job fails loudly instead of opening a PR that blanks a row; `gh_json` now logs the failing command and gh's stderr. A workflow with genuinely no runs still returns `[]` and stays ⬜. Test: `tests/test_a_failed_run_query_is_not_an_untested_cell.py`. If a whole row goes ⬜ with no run named, re-derive it before believing it: `gh run view RUN_ID --json jobs` on the newest `build-VARIANT.yml` run and look for `/ Promote` conclusions.
