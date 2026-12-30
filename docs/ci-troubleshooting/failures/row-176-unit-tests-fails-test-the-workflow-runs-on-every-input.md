---
symptom: "Unit Tests fails `test_the_workflow_runs_on_every_input_the_flake_reads` with `paths miss flake inputs` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))"
area: "workflow"
legacy_row: 176
---

# Unit Tests fails `test_the_workflow_runs_on_every_input_the_flake_reads` with …

**Symptom:** Unit Tests fails `test_the_workflow_runs_on_every_input_the_flake_reads` with `paths miss flake inputs` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))

**Measured cause:** `flake.nix` reads a new `./` path (`build_scripts/checks/verify-branding.sh`, `verify-base-contract.sh`) that the push/pull_request path filters of `build-icefish.yml` do not list, so a change to it would not run the NixOS VM test

**Fix:** Add the path to both the `push.paths` and `pull_request.paths` filters
