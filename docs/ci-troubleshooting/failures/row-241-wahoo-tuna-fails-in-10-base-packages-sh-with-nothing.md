---
symptom: "`wahoo:tuna` fails in `10-base-packages.sh` with `nothing provides libcodec2.so.1.2()(64bit) needed by libavcodec-free-9.0.2-5.eln159.x86_64`. PR #5995 for [#4955](https://github.com/tuna-os/tunaOS/issues/4955) got it, and that PR changes no image."
area: "workflow"
legacy_row: 241
---

# `wahoo:tuna` fails in `10-base-packages.sh` with …

**Symptom:** `wahoo:tuna` fails in `10-base-packages.sh` with `nothing provides libcodec2.so.1.2()(64bit) needed by libavcodec-free-9.0.2-5.eln159.x86_64`. PR #5995 for [#4955](https://github.com/tuna-os/tunaOS/issues/4955) got it, and that PR changes no image.

**Measured cause:** Fedora ELN moved codec2 without a rebuild of ffmpeg. Measured 2026-12-22 in the ELN Extras `primary.xml`: `codec2-1.3.0-1.eln161` provides only `libcodec2.so.1.3`, and `libavcodec-free-9.0.2-5.eln159` still requires `libcodec2.so.1.2`. The PR started the build because it edits `scripts/lib/installer_medium.py`. `scripts/lib/tunaos_config.py` loads that file to validate `tunaos.toml`, so it is a true input of the image build.

**Fix:** ELN did the rebuild: on 2026-12-23 `libavcodec-free-9.0.3-3.eln161` requires `libcodec2.so.1.3`. The same step then stopped on row 245. Wahoo was on hold for that from 2026-12-23 to 2026-12-24. If the error returns, measure the four indexes again first. Do not add `scripts/lib/installer_medium.py` to the inert list of the detector (row 191).
