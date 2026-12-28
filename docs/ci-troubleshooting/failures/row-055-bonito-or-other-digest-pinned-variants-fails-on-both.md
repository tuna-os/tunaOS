---
symptom: "Bonito (or other digest-pinned variants) fails on both base architectures with `manifest unknown` / 404 (run 32965043165)"
area: "general"
legacy_row: 55
---

# Bonito (or other digest-pinned variants) fails on both base architectures with …

**Symptom:** Bonito (or other digest-pinned variants) fails on both base architectures with `manifest unknown` / 404 (run 32965043165)

**Root cause:** Quay/Docker garbage-collects untagged base image manifests upstream after newer builds land. The repository-wide scheduled check at 22:20 UTC was too far from the 11:20 UTC build to catch midday upstream deletions, and the matrix configuration lacked Renovate digest automation

**Fix:** (1) Added a Renovate `customManager` in `renovate.json` for the matrix `base_image:` pins; (2) added scoped variant preflight to `scripts/check-base-image-pins.sh`; (3) `build-variant.yml` runs `check-base-image-pins.sh` for the target variant in `generate_matrix` before matrix execution. Regression test: `tests/regressions/test_issue_2113_bonito_checks_its_pin_before_the_matrix.py` (tunaOS#2113)
