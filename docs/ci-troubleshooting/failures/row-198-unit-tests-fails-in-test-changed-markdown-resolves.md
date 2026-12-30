---
symptom: "`Unit Tests` fails in `test_changed_markdown_resolves_references` with `unresolved doc references` for a line the pull request did not change; the same test passes locally ([#6092](https://github.com/tuna-os/tunaOS/pull/6092))"
area: "build"
legacy_row: 198
---

# `Unit Tests` fails in `test_changed_markdown_resolves_references` with …

**Symptom:** `Unit Tests` fails in `test_changed_markdown_resolves_references` with `unresolved doc references` for a line the pull request did not change; the same test passes locally ([#6092](https://github.com/tuna-os/tunaOS/pull/6092))

**Measured cause:** The check reads the whole of each Markdown file that the change touches, so an edit exposes older references in that file. In #6092 it was the path of the matrix planner in tuna-os/iso-builder. A checkout with no `origin/main` or `upstream/main` has no base, so the test does not check the changed files.

**Fix:** Name the base: `python3 tests/test_doc_references.py --base <base commit>`. Correct the reference, or add a path of another repository to `tests/doc_references_allowlist.txt` with a reason.
