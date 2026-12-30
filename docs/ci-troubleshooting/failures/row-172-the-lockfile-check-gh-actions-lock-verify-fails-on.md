---
symptom: "The `lockfile` check (`gh actions-lock --verify`) fails on every PR with `Unused lockfile entry sigstore/cosign-installer@756fe2d2... no uses: in this workflow references it` for `.github/workflows/verify-sibling-signatures.yml` (PR #5830, lockfile run on 2bf6680c8)"
area: "signing"
legacy_row: 172
---

# The `lockfile` check (`gh actions-lock --verify`) fails on every PR with …

**Symptom:** The `lockfile` check (`gh actions-lock --verify`) fails on every PR with `Unused lockfile entry sigstore/cosign-installer@756fe2d2... no uses: in this workflow references it` for `.github/workflows/verify-sibling-signatures.yml` (PR #5830, lockfile run on 2bf6680c8)

**Measured cause:** #5739 replaced that workflow's `uses: sigstore/cosign-installer` step with `run: .github/scripts/install-cosign.sh` (#5812) but kept its line in `.github/workflows/actions.lock`. The checker maps each workflow to the actions it uses, so a removed `uses:` leaves a stale entry.

**Fix:** Delete the workflow's stale line from `actions.lock`. Keep the action's `dependencies:` block while another action still pins it transitively (here `projectbluefin/actions@v1`). Run `gh actions-lock --verify` after any edit that adds or removes a `uses:` step.
