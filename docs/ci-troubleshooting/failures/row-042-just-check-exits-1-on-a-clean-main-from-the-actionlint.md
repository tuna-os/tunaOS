---
symptom: "`just check` exits 1 on a clean `main` from the `actionlint` step, with `SC2193` (\"The arguments to this comparison can never be equal\") in `desktop-contract-sweep.yml` and `SC2094` (\"Make sure not to read and write the same file in the same pipeline\") in `installer-smoke.yml` (actionlint 1.7.12; shellcheck 0.9.0 and 0.11.0)"
area: "installer"
legacy_row: 42
---

# `just check` exits 1 on a clean `main` from the `actionlint` step, with `SC2193` ("The …

**Symptom:** `just check` exits 1 on a clean `main` from the `actionlint` step, with `SC2193` ("The arguments to this comparison can never be equal") in `desktop-contract-sweep.yml` and `SC2094` ("Make sure not to read and write the same file in the same pipeline") in `installer-smoke.yml` (actionlint 1.7.12; shellcheck 0.9.0 and 0.11.0)

**Root cause:** Two real script defects, not lint noise. **SC2193:** `[[ "${{ matrix.variant }}" == hummingbird* ]]` puts a template expansion in a shell test; actionlint substitutes a placeholder, so shellcheck sees a constant. **SC2094:** the "no tunaos-live-session journal" check was inside the command group that redirects to `"$out"`, so its `grep` read the log while the group was still writing it, and its `::notice::` went into the log file, not to the annotations. The bare-tag match also matched the section header that the capture writes into `"$out"` on every run, so the notice could never fire

**Fix:** Use the step's `$VARIANT` env var in the tests. Move the check after the group closes, and match the journal's `tunaos-live-session[pid]:` form. Do not add either code to the `-ignore` list in `just/utilities.just`: that hides a real finding. `tests/regressions/test_issue_2668_*.py` runs the real notice block against a header-only log. **The rule:** before you ignore a new shellcheck code, read the script it points at
