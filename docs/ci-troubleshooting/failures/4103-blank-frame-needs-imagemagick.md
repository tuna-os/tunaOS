---
symptom: "assert 'failed' == 'blocked'"
area: "installer"
---

# A blank frame is `failed` instead of `blocked` where ImageMagick is missing

**Symptom:** `test_fault_is_not_a_pass[blank-wallpaper-blocked]` fails with
`assert 'failed' == 'blocked'` in the pytest job, and passes on a host with
ImageMagick.

**Cause:** `stddev()` in `scripts/install-checkpoints.py` returns -1 without
ImageMagick. The visual receipt read that as "not measured", so it skipped the
blank-frame check and judged an unpainted screen against the artwork. The runner
image of the pytest job and of `image-installer.yml` did not provide it.

**Fix:** `scripts/installer-e2e/visual_receipt.py` measures the deviation with
Pillow when `stddev()` returns -1. `image-installer.yml` installs `imagemagick`,
which the dark-UI OCR pass also needs. The tests run with `IM = None`.
