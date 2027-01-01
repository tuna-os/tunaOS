---
symptom: "Promote fails at `Sign the promoted index` with `Are you sure you would like to continue? [y/N] Error: signing [...]: signing digest: user declined the prompt`, and `cosign verify ghcr.io/tuna-os/marlin:tuna` says \"no signatures found\" (Build Marlin run 44720498099, job 136371550103; Build Bonito run 44730012078; [#4831](https://github.com/tuna-os/tunaOS/issues/4831))"
area: "signing"
---

# Promote fails at `Sign the promoted index` with …

**Symptom:** Promote fails at `Sign the promoted index` with `Are you sure you would like to continue? [y/N] Error: signing [...]: signing digest: user declined the prompt`, and `cosign verify ghcr.io/tuna-os/marlin:tuna` says "no signatures found" (Build Marlin run 44720498099, job 136371550103; Build Bonito run 44730012078; [#4831](https://github.com/tuna-os/tunaOS/issues/4831))

**Measured cause:** cosign v3 prompts before it uploads to the transparency log, and a runner's stdin answers no. The `sign` job sets `COSIGN_YES`; the `tag-image` job did not. The step runs after every tag has been copied, so the bare tag points to an unsigned index (marlin:tuna `sha256:b2b4e5b9…`).

**Fix:** `tag-image` sets `COSIGN_YES: "true"`. Promote records each `<repo>@<digest>` its copies write, then signs and verifies each one. `tests/regressions/test_issue_4831_every_promoted_index_is_signed.py` runs the steps under a cosign stub that prompts and checks that every workflow step that calls `cosign sign`, `cosign sign-blob` or `cosign attest` runs non-interactively.
