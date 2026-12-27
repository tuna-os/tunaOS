---
symptom: "`marlin:tuna` stops with `target not found: tuna-desktop=1.0.0beta.3-1` on `linux/amd64` and `linux/arm64` ([#5954](https://github.com/tuna-os/tunaOS/issues/5954), [#5425](https://github.com/tuna-os/tunaOS/issues/5425), Build Marlin run 51023904440)"
area: "desktop"
legacy_row: 195
---

# `marlin:tuna` stops with `target not found: tuna-desktop=1.0.0beta.3-1` on `linux/amd64` …

**Symptom:** `marlin:tuna` stops with `target not found: tuna-desktop=1.0.0beta.3-1` on `linux/amd64` and `linux/arm64` ([#5954](https://github.com/tuna-os/tunaOS/issues/5954), [#5425](https://github.com/tuna-os/tunaOS/issues/5425), Build Marlin run 51023904440)

**Measured cause:** The pacman index keeps one version of a package. When tunaos-packages publishes a new `tuna-desktop`, the version that `tunaos.toml` pins is no longer served.

**Fix:** Read the version with `python3 scripts/ghcr-repo-shim.py --port 18099` and `curl http://127.0.0.1:18099/pacman/arch/x86_64/tunaos.db \| tar -tzf -`, for `x86_64` and for `aarch64`. Move both `tunaos/tuna-desktop=` pins in `tunaos.toml` and the two assertions in `tests/test_tuna_admission.py`. Move the pin in `experiences/tuna/README.md` too. The RPM and DEB pins name other indexes: check those before you change them. Then check that the new package meets the desktop contract: beta.4 ships `tuna-greeter` inactive, and `tuna_greeter_contract` in `build_scripts/checks/verify-desktop-experience.sh` rejects an image that starts it. The beta.4 image is unproven until a Build Marlin run passes on both platforms. Test: `tests/regressions/test_issue_5425_marlin_tuna_pin_and_inactive_greeter.py`.
