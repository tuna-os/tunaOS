---
symptom: "quay.io/fedora/fedora-bootc: manifest unknown"
area: "workflow"
---

# quay.io deleted the pinned fedora-bootc:45 digest of the Aurora trial

**Symptom:** The jobs of `aurora-trial.yml` that start from `build_scripts/asahi/Containerfile.aurora-trial` cannot pull their base: `quay.io/fedora/fedora-bootc: manifest unknown` (run 52776620795). Every pull request that starts the workflow is red.

**Measured cause:** quay.io keeps the digests of the pre-release `45` tag for only some days. The pin was changed on 2026-12-25, 2026-12-27 and 2026-12-28, and it was gone again on 2026-12-29 (run 52530570683).

**Fix:** The trial takes the tag through `ARG BASE_IMAGE`. The image is never published, and the pin test names the exemption. Do not do this for an image that is published.
