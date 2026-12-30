---
symptom: "`cosign verify ghcr.io/tuna-os/<image>:<tag>` says \"no signatures found\" although each platform manifest verifies (found by bootsahi, 2026-11-20)"
area: "signing"
---

# `cosign verify ghcr.io/tuna-os/<image>:<tag>` says "no signatures found" although each …

**Symptom:** `cosign verify ghcr.io/tuna-os/<image>:<tag>` says "no signatures found" although each platform manifest verifies (found by bootsahi, 2026-11-20)

**Measured cause:** Promote's `skopeo copy --all` rewrites the index: it adds `io.github.containers.compression.zstd` annotations, so the bare tag's index digest (bonito:gnome sha256:03cd014c…) is not the `-candidate` digest the Sign job signed (sha256:0752fbf9…).

**Fix:** Promote signs the index it wrote (`--digestfile`) in the image repository and every alias, then verifies it against the workflow identity.
