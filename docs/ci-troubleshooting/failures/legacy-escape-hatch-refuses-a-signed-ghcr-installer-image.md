---
symptom: "Escape Hatch refuses a signed GHCR installer image: `receipt attestation bundle: no attestation bundle among N referrers`."
area: "signing"
---

# Escape Hatch refuses a signed GHCR installer image …

**Symptom:** Escape Hatch refuses a signed GHCR installer image: `receipt attestation bundle: no attestation bundle among N referrers`.

**Measured cause:** The publish step signed the manifest but attested no qualification receipt, and the manifest had no `org.tunaos.installer.receipt-sha256` annotation. tacklebox write-medium needs both and needs them to match.

**Fix:** The publish step writes a qualification receipt, `chunk-publish.py --receipt=` puts its sha256 in the manifest, and `cosign attest --type https://tunaos.dev/installer/receipt/v1` attests the same digest ([#5565](https://github.com/tuna-os/tunaOS/pull/5565)).
