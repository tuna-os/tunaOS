---
symptom: "`lint / Lint` fails with `::error::invalid JSON in ./tests/fixtures/package-base-observation-v1/bad-json/observation.json`, on a conformance case that is meant to be unparseable ([#3475](https://github.com/tuna-os/tunaOS/issues/3475))"
area: "build"
legacy_row: 292
---

# `lint / Lint` fails with …

**Symptom:** `lint / Lint` fails with `::error::invalid JSON in ./tests/fixtures/package-base-observation-v1/bad-json/observation.json`, on a conformance case that is meant to be unparseable ([#3475](https://github.com/tuna-os/tunaOS/issues/3475))

**Measured cause:** The JSON gate parses every `*.json` file in the tree. A new negative fixture was not in `invalid_json_fixtures`.

**Fix:** Add the file to `invalid_json_fixtures` in `scripts/run-config-lint.sh` and to the parameters of the fixture test in `tests/test_lint_gate_policy.py`. Run `./scripts/run-config-lint.sh json`.
