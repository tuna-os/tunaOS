---
symptom: "Published images have no SBOM attestation"
area: build
---

# Published images have no SBOM attestation

**Symptom.** `scripts/check-sbom-coverage.py` lists images under "No
attestation". On 2026-12-31 it was 62 of 243 published platform images, mostly
bonito, grouper, stingray, wahoo and wolffish. Every `Attest SBOMs` run was green.

**Cause.** Two faults, and no check to see either one.

- `on.workflow_run.workflows` takes glob patterns. `Build Wahoo [experimental]`
  is a character class there, so it never matched. No stingray, wahoo or
  wolffish build was attested (build runs 52077181675, 51914803816 and
  52765765566 have `sbom-*` artifacts and no `Attest SBOMs` run after them).
- Attestation ran once, after the build. The bonito and grouper `:stable` images
  dated 2026-12-22 were built while the attest step timed out (#5964). Their
  newer `:testing` images had SBOMs, but `:stable` stayed on the old digests.

A third, smaller gap: a build that `github-actions[bot]` dispatched (51945433908,
51945431062) started no `Attest SBOMs` run, so `bonito:gnome-t2` and
`gnome-x13s` had none.

**Fix.** The three workflows are now named `(experimental)`. `attest-sbom.yml` now runs
daily: it scans each published digest that has no attestation, attests it, and
fails if a gap is left. To run it by hand, dispatch it with no `run_id`.
