---
symptom: "Lint fails with `Package source policy violations: build_scripts/lib/packages.sh:78: zypper --gpg-auto-import-keys` on a PR that only moves code ([#5666](https://github.com/tuna-os/tunaOS/pull/5666))"
area: "workflow"
legacy_row: 196
---

# Lint fails with …

**Symptom:** Lint fails with `Package source policy violations: build_scripts/lib/packages.sh:78: zypper --gpg-auto-import-keys` on a PR that only moves code ([#5666](https://github.com/tuna-os/tunaOS/pull/5666))

**Measured cause:** `unsigned_source_errors` in `scripts/check-package-sources.py` read every `+` line of `git diff -U0` as new. A pure move from `lib.sh` to `lib/packages.sh` re-adds the two existing zypper refreshes; lint run 50295917793.

**Fix:** The gate now pairs each added line with a removed line of the same text and skips it as a move. A second copy still fails. `tests/regressions/test_issue_5666_a_moved_unsigned_line_is_not_an_addition.py`.
