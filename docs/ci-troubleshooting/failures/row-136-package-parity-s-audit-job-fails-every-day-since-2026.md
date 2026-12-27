---
symptom: "Package Parity's `audit` job fails every day since 2026-12-07. The `--audit gnome` table stops after `bonito-rawhide` with no error message, then `Process completed with exit code 1` (runs 47930091284 and 48157818291, [#5573](https://github.com/tuna-os/tunaOS/issues/5573)). docs/MATRIX-STATUS.md then withdraws parity as `digest-mismatch` on most cells, because the newest evidence is older than the published images"
area: "desktop"
legacy_row: 136
---

# Package Parity's `audit` job fails every day since 2026-12-07. The `--audit gnome` table …

**Symptom:** Package Parity's `audit` job fails every day since 2026-12-07. The `--audit gnome` table stops after `bonito-rawhide` with no error message, then `Process completed with exit code 1` (runs 47930091284 and 48157818291, [#5573](https://github.com/tuna-os/tunaOS/issues/5573)). docs/MATRIX-STATUS.md then withdraws parity as `digest-mismatch` on most cells, because the newest evidence is older than the published images

**Measured cause:** `gurnard:base` and `grouper:base` publish only the `# NO PACKAGE DATABASE IN IMAGE` marker (tunaos-packages#135). `names()` drops comment lines with `grep -v '^#'`; on a marker-only list grep matches nothing and exits 1. With `set -euo pipefail` the assignment `nb=$(names ... \| wc -l)` fails and the script exits. Every later variant and every desktop after gnome is not measured

**Fix:** `names()` tolerates an empty match. `--audit` records a base or desktop with no package lines as `unmeasured` (rendered ⬜, not ok and not BROKEN) and continues. `tests/regressions/test_issue_5573_parity_audit_survives_a_marker_only_list.py`
