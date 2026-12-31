---
symptom: "`Sign` fails with `failed with a non-transient error (exit 1); not retrying.` and the annotation does not say why (run 52957574242, flounder kde)"
area: "signing"
---

# `Sign` fails with a "non-transient error" annotation that does not say why

**Symptom:** `Sign` fails with `failed with a non-transient error (exit 1); not retrying.` and the annotation does not say why (run 52957574242, flounder kde)

The job was `🐡-flounder / kde / Sign`, and kde was not promoted.

**Root cause:** Not known for that run: the annotation did not carry cosign's message. `cosign_retry` printed cosign's output to the job log only.

**Fix:** The annotation now ends with `Last output:` and cosign's last non-blank line. Retry rules did not change. Regression: `tests/bats/test_cosign_retry.bats` (#6595).
