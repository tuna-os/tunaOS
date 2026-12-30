---
symptom: "`podman images -a` returns nothing at all — bug #18's query came back empty"
area: "general"
legacy_row: 19
---

# `podman images -a` returns nothing at all — bug #18's query came back empty

**Symptom:** `podman images -a` returns nothing at all — bug #18's query came back empty

**Root cause:** **Root cause of the entire bugs #13-18 saga**: TunaOS's tacklebox pipeline doesn't embed a local OCI image store into the live squash at all — no `podman images` entries, no `/usr/share/tuna-installer/oci-store`, no `/var/lib/superiso-store` (both nonexistent). The live system boots as a deployed ostree/bootc filesystem directly, never "as a container" with a local copy anywhere. Confirmed by reading `projectbluefin/dakota-iso`'s own git history (commit `57c9672`): they hit the identical bug class and fixed it by *actually embedding* an OCI layout at `/var/lib/containers/oci-store` and pointing `image`/`local_imgref` at `oci:<path>` — infrastructure TunaOS's tacklebox doesn't build (a separate, out-of-scope feature)

**Fix:** Set the recipe's `image` field (not just `targetImgref`) to the real `ghcr.io/tuna-os/<variant>:<flavor>` ref. This routes through fisherman's `bootcViaContainer` instead of `bootcDirect` — `CheckImage()` correctly sees nothing local, actually `podman pull`s over the network, then runs bootc inside that freshly pulled container. This is fisherman's normal designed path for a machine with no embedded local store (i.e. a real production install target)
