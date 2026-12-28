---
symptom: "The installer publish step pushes the image, then `cosign sign` fails with `failed to upload layer: POST https://ghcr.io/v2/tuna-os/<repo>-installer/blobs/uploads/: UNAUTHORIZED: unauthenticated` and `sign failed with a non-transient error` (brussels:xfce publish run 47724097742)."
area: "signing"
---

# The installer publish step pushes the image, then `cosign sign` fails with …

**Symptom:** The installer publish step pushes the image, then `cosign sign` fails with `failed to upload layer: POST https://ghcr.io/v2/tuna-os/<repo>-installer/blobs/uploads/: UNAUTHORIZED: unauthenticated` and `sign failed with a non-transient error` (brussels:xfce publish run 47724097742).

**Measured cause:** skopeo and cosign keep separate registry logins. The step logged in with `skopeo login` only, so the push worked and the signature upload had no credentials.

**Fix:** The step runs `cosign login ghcr.io` with the same token before it signs ([#5557](https://github.com/tuna-os/tunaOS/pull/5557)). `tests/test_installer_publish_logs_cosign_in.py` holds it. A step that pushes with one tool and signs with another needs a login for each.
