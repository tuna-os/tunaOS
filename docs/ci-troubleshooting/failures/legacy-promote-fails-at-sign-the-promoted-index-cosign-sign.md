---
symptom: "Promote fails at `Sign the promoted index`: `cosign sign` prints `Pushing signature to: ghcr.io/tuna-os/<image>`, the next `cosign verify` says `Error: no signatures found`, then `verify failed with a non-transient error (exit 10); not retrying` (bonito-rawhide:gnome run 49892107268, [#5811](https://github.com/tuna-os/tunaOS/issues/5811))"
area: "signing"
---

# Promote fails at `Sign the promoted index`: `cosign sign` prints …

**Symptom:** Promote fails at `Sign the promoted index`: `cosign sign` prints `Pushing signature to: ghcr.io/tuna-os/<image>`, the next `cosign verify` says `Error: no signatures found`, then `verify failed with a non-transient error (exit 10); not retrying` (bonito-rawhide:gnome run 49892107268, [#5811](https://github.com/tuna-os/tunaOS/issues/5811))

**Measured cause:** The sign had just pushed the signature, so the digest and identity were the same on both calls. The failure is a read right after the write, which ghcr.io did not yet serve. `cosign-retry.sh` classed every non-Sigstore error as final. Inferred from that sequence; the registry's lag was not measured.

**Fix:** `cosign_retry` retries a `cosign verify` that finds no signature for `SIGN_VERIFY_LAG_SECONDS` (300), then fails. Other commands are not retried. Bats: `test_cosign_retry.bats` (registry read-after-write lag).
