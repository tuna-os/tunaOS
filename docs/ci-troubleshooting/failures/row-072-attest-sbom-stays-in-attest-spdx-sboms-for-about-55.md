---
symptom: "`Attest SBOM` stays in `Attest SPDX SBOMs` for about 55 minutes, is cancelled, and leaves images unattested (runs 39063218231, 39059314507, 39052662468 and 11 more, #3373)"
area: "signing"
legacy_row: 72
---

# `Attest SBOM` stays in `Attest SPDX SBOMs` for about 55 minutes, is cancelled, and leaves …

**Symptom:** `Attest SBOM` stays in `Attest SPDX SBOMs` for about 55 minutes, is cancelled, and leaves images unattested (runs 39063218231, 39059314507, 39052662468 and 11 more, #3373)

**Root cause:** `cosign_retry` checked its wall-clock deadline only between attempts and ran cosign directly, so a cosign child that stopped responding outlived `SIGN_DEADLINE_MINUTES` (10 in `attest-sbom.yml`) until Actions cancelled the job

**Fix:** Every invocation now runs under GNU `timeout` with the remaining budget (`SIGN_KILL_AFTER_SECONDS` grace before SIGKILL). A hang with no Sigstore error prints `COSIGN_TIMEOUT` and is not retried; a hang after a Sigstore 5xx still ends in `SIGSTORE_OUTAGE`. Regression: `tests/bats/test_cosign_retry.bats` hangs a binary, a SIGTERM-ignoring binary and a shell function
