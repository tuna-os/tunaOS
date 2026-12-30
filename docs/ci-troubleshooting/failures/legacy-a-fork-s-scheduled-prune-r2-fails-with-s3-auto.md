---
symptom: "A fork's scheduled `Prune R2` fails with `s3.auto.amazonaws.com` / empty credentials. The old grouped ISO upload and NVIDIA release-asset audit had the same fault."
area: "nvidia"
---

# A fork's scheduled `Prune R2` fails with `s3.auto.amazonaws.com` / empty credentials. The …

**Symptom:** A fork's scheduled `Prune R2` fails with `s3.auto.amazonaws.com` / empty credentials. The old grouped ISO upload and NVIDIA release-asset audit had the same fault.

**Measured cause:** The four `R2_*` secrets are TunaOS's own bucket and are empty in a fork; empty creds make rclone fall back to an AWS endpoint. `tests/test_r2_optional_for_forks.py` lists every R2 step and its guard.

**Fix:** Fixed: those steps are skipped unless all four secrets are set (`env.R2_CONFIGURED`). A fork needs no R2 secrets; to publish to your own bucket set all four. #5544 removed the grouped ISO upload and the NVIDIA release-asset audit. Reproduce the table with `python tests/test_r2_optional_for_forks.py`.
