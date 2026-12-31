---
symptom: "`snapper:gnome` installer stage 7 (switch-rollback) fails: `candidate: ghcr.io/tuna-os/snapper@sha256:d831...` equals `baseline`, then `error: Switching: Composefs Switching: Target image has the same fs-verity digest as the existing Some(Booted) deployment` (run 48599498654, [#5662](https://github.com/tuna-os/tunaOS/issues/5662))"
area: "installer"
legacy_row: 161
---

# `snapper:gnome` installer stage 7 (switch-rollback) fails …

**Symptom:** `snapper:gnome` installer stage 7 (switch-rollback) fails: `candidate: ghcr.io/tuna-os/snapper@sha256:d831...` equals `baseline`, then `error: Switching: Composefs Switching: Target image has the same fs-verity digest as the existing Some(Booted) deployment` (run 48599498654, [#5662](https://github.com/tuna-os/tunaOS/issues/5662))

**Measured cause:** `sibling_candidate.py` only read `nightly-YYYYMMDD` tags. Snapper publishes `gnome` and `gnome-YYYYMMDD` (`skopeo list-tags docker://ghcr.io/tuna-os/snapper`: `gnome-20261203` .. `gnome-20261210`, no `nightly-*`), so the pick fell back to the baseline, which the installed Snapper system already boots (the medium installs the published image as is; brussels boots the medium's own build, so its baseline switch is real). bootc's composefs backend refuses a switch to the booted digest

**Fix:** `sibling_candidate.py` takes the flavor from the tag of the cell image (`snapper:gnome` gives `gnome`) and reads `<flavor>-YYYYMMDD` tags: the newest newer build, else the newest older build with another digest, else no candidate (empty output, so stage 7 stays `todo` instead of attempting the same-digest switch). Nightly-tagged siblings keep the never-downgrade rule (#5494). Test: `tests/regressions/test_issue_5662_snapper_stage7_flavor_dated_tags.py`
