---
symptom: "`Install cosign for the promoted index` fails with `curl: (22) The requested URL returned error: 504` and the Promote job dies without retrying (`sailfin:cosmic`, run 49887451608, [#5812](https://github.com/tuna-os/tunaOS/issues/5812))"
area: "signing"
legacy_row: 154
---

# `Install cosign for the promoted index` fails with …

**Symptom:** `Install cosign for the promoted index` fails with `curl: (22) The requested URL returned error: 504` and the Promote job dies without retrying (`sailfin:cosmic`, run 49887451608, [#5812](https://github.com/tuna-os/tunaOS/issues/5812))

**Measured cause:** `sigstore/cosign-installer` runs one `curl -f` against github.com/sigstore/cosign/releases with no retry, so one CDN 504 fails the job. The build was fine.

**Fix:** `.github/scripts/install-cosign.sh VERSION` retries with backoff and verifies the SHA-256 from `cosign_checksums.txt`. Workflows must call it instead of the action (9 `sigstore/cosign-installer` steps, a maintainer edit under `.github/workflows/`). `tests/regressions/test_issue_5812_cosign_install_retries.py` ratchets the open call sites (it fails on a new one, and on a fixed one still listed); the maintainer PR empties its `KNOWN_RETRYLESS_CALL_SITES`.
