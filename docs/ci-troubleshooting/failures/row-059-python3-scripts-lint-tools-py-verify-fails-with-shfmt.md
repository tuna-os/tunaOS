---
symptom: "`python3 scripts/lint_tools.py verify` fails with `shfmt: expected 3.14.1, got 3.14.1` on a host whose shfmt is from Homebrew"
area: "build"
legacy_row: 59
---

# `python3 scripts/lint_tools.py verify` fails with `shfmt: expected 3.14.1, got 3.14.1` on …

**Symptom:** `python3 scripts/lint_tools.py verify` fails with `shfmt: expected 3.14.1, got 3.14.1` on a host whose shfmt is from Homebrew

**Root cause:** The contract's shfmt regex was `^v3\.14\.1$`, copied from the release asset, which prints `v3.14.1`. The Homebrew build of the same version prints `3.14.1` with no `v`; measured on this host, both binaries side by side. The same version was rejected because of the prefix

**Fix:** Regex is `^v?3\.14\.1$`; `tests/test_lint_tools.py::test_homebrew_shfmt_version_format_is_accepted` covers the Homebrew format. Real version drift (just 1.58.0 vs 1.59.0) still fails
