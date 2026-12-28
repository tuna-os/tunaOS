---
symptom: "`https://tunaos.org/api/build-health` returns 503 with `build_health_unavailable` ([#5986](https://github.com/tuna-os/tunaOS/issues/5986))"
area: "build"
legacy_row: 197
---

# `https://tunaos.org/api/build-health` returns 503 with `build_health_unavailable` (#5986)

**Symptom:** `https://tunaos.org/api/build-health` returns 503 with `build_health_unavailable` ([#5986](https://github.com/tuna-os/tunaOS/issues/5986))

**Measured cause:** The Worker in tuna-os/docs reads `docs/build-health.json` from `main` here, and no script wrote that file. The Worker also returns 503 for a feed that breaks one of its rules: the target list or `coverageDigest` differs from its own copy, or a row says `healthy` without a package receipt and matching digests.

**Fix:** `scripts/gen-build-health.py` writes the feed in the `Matrix Status` workflow. If the 503 comes back, run `python3 -m pytest tests/test_build_health.py`, then compare `schemas/build-health-required.json` with `src/data/build-health-required.json` in tuna-os/docs. The two must be the same. If `test_the_target_list_is_the_current_matrix` fails, a variant or flavor changed in `tunaos.toml`: run `python3 scripts/contracts/targets.py --output schemas/build-health-required.json` and `scripts/gen-build-health.py`, then copy the list to tuna-os/docs and move its tunaOS source pin to the merged commit. The 503 stays until that tuna-os/docs change is deployed.
