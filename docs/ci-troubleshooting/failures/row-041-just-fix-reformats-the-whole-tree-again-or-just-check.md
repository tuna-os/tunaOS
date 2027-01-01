---
symptom: "`just fix` reformats the whole tree again, or `just check` disagrees with the CI lint job on an untouched workflow"
area: "workflow"
legacy_row: 41
---

# `just fix` reformats the whole tree again, or `just check` disagrees with the CI lint job …

**Symptom:** `just fix` reformats the whole tree again, or `just check` disagrees with the CI lint job on an untouched workflow

**Root cause:** The formatter and workflow linters were installed independently: local checks accepted whatever Homebrew put first on `PATH`, CI installed current Homebrew formulae, and only shfmt had a separate partial pin. A local actionlint 1.7.7 therefore reported SC2153 on code that CI's actionlint 1.7.12 accepted; changing the workflow would have hidden a tool-version mismatch rather than fixed source

**Fix:** `toolchain/lint-tools.json` now holds the reviewed actionlint, ShellCheck, just and shfmt release assets and SHA-256 values. `scripts/lint_tools.py` verifies the asset before installation and rejects wrong or shadowed versions before formatting or linting. `scripts/run-config-lint.sh` supplies the commands and positive/invalid fixtures to both `just check` and `lint.yml`; actionlint is gating in both. Run `just setup`, ensure its bin directory precedes older tools on `PATH`, then rerun. **The rule:** a formatter or config linter that local and CI both enforce has one version, source and gate policy.
