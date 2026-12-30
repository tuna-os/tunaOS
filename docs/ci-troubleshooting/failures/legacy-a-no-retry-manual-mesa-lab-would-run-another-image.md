---
symptom: "A no-retry manual Mesa lab would run another image-build attempt or remove unrelated Buildah containers"
area: "mesa"
---

# A no-retry manual Mesa lab would run another image-build attempt or remove unrelated …

**Symptom:** A no-retry manual Mesa lab would run another image-build attempt or remove unrelated Buildah containers

**Measured cause:** Source review of `scripts/build-image-inner.sh` found an unconditional three-attempt loop and `buildah rm -a` on failure. This is the stock wrapper's policy, not evidence from an executed Mesa experiment.

**Fix:** The isolated lab uses one unchanged native Containerfile build, canonical generated inputs and owned resources. Do not patch-copy the wrapper, weaken its production policy or call it a successful runtime comparison.
