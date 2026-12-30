---
symptom: "`flounder-sid:gnome`, `:kde` and `:xfce` stay `unmeasured` (⬜) in the parity table although `package-parity.yml` lists flounder-sid ([#5816](https://github.com/tuna-os/tunaOS/issues/5816))"
area: "desktop"
legacy_row: 151
---

# `flounder-sid:gnome`, `:kde` and `:xfce` stay `unmeasured` (⬜) in the parity table …

**Symptom:** `flounder-sid:gnome`, `:kde` and `:xfce` stay `unmeasured` (⬜) in the parity table although `package-parity.yml` lists flounder-sid ([#5816](https://github.com/tuna-os/tunaOS/issues/5816))

**Measured cause:** `flounder-sid:base` and its desktops still publish the `# NO PACKAGE DATABASE IN IMAGE` artifact from before the #5643 fix, so `fetch` returned a list that names no package and the audit recorded `unmeasured: ... publishes no package list`. `fetch` only queried the image when the artifact was missing.

**Fix:** `scripts/package-parity.sh` `fetch` now treats a marker-only artifact as absent and queries the image (dpkg-query), keeping the marker only if the image answers nothing. Test: `tests/regressions/test_issue_5816_*.py`. CI must confirm with a `package-parity.yml` run that the three cells show a verdict and `tested_digest`.
