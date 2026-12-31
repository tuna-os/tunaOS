---
symptom: "`tests/test_matrix_evaluator.py::test_composite_section_renders_what_the_evaluator_decides` fails only in a full pytest run, with `tuna-os/tunaos` in one evidence link and `tuna-os/tunaOS` in the other"
area: "build"
legacy_row: 66
---

#  …

**Symptom:** `tests/test_matrix_evaluator.py::test_composite_section_renders_what_the_evaluator_decides` fails only in a full pytest run, with `tuna-os/tunaos` in one evidence link and `tuna-os/tunaOS` in the other

**Root cause:** `gen-matrix-status.py` now reads `REPO` from `GITHUB_REPOSITORY`, and `tests/test_boot_report_gh.py` sets that variable to `tuna-os/tunaos` at import, so a module loaded later in the same session inherits it. Measured with the 88 test files that mention the touched workflows and scripts (1 failure in 2127)

**Fix:** The test compares against `gms.REPO`. A test that loads a module reading the environment at import clears or sets the variable first (`monkeypatch`), as `test_derived_publish_refs.py` does
