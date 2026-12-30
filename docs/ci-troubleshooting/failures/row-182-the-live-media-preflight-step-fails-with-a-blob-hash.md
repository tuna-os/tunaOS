---
symptom: "The `Live media preflight` step fails with a blob-hash error (fisherman exits other than 1 with the disk error, [#4904](https://github.com/tuna-os/tunaOS/issues/4904)); the same step in `iso-e2e.yml`, `live-iso-bootc.yml` and `reusable-build-artifacts.yml`. On a good group ISO from `scripts/build-iso-group.sh` it also failed with `missing .../etc/bootc-installer/recipe.json` (the grouped publish workflow was retired in [#6054](https://github.com/tuna-os/tunaOS/pull/6054))"
area: "installer"
legacy_row: 182
---

# The `Live media preflight` step fails with a blob-hash error (fisherman exits other than …

**Symptom:** The `Live media preflight` step fails with a blob-hash error (fisherman exits other than 1 with the disk error, [#4904](https://github.com/tuna-os/tunaOS/issues/4904)); the same step in `iso-e2e.yml`, `live-iso-bootc.yml` and `reusable-build-artifacts.yml`. On a good group ISO from `scripts/build-iso-group.sh` it also failed with `missing .../etc/bootc-installer/recipe.json` (the grouped publish workflow was retired in [#6054](https://github.com/tuna-os/tunaOS/pull/6054))

**Measured cause:** An embedded OCI blob in the live medium is corrupt or truncated, so the fisherman shipped in the ISO fails strict hash validation before it reaches the `/never-a-device` disk check. For the missing `recipe.json`: `scripts/build-iso-group.sh` sets `shared_store.dedup`, so tacklebox writes one `LiveOS/combined.rootfs.sfs` with each desktop in its own top-level directory, and the script looked for `/etc` at the top of the image. It also unpacked every root in full before it looked for a receipt. Reproduced on a small ISO with that layout, not on a published group ISO.

**Fix:** Rebuild the medium; an ISO that fails this step is not boot-gated or uploaded. In `reusable-build-artifacts.yml` the upload also runs after a boot gate failure, so its condition names the preflight outcome (`tests/test_live_media_preflight_order.py`). A `live-media-preflight: not run: no media-input.json receipt` notice is not a pass: `tacklebox build` writes no receipt, but the ISO embeds an offline payload (normally `LiveOS/store.squashfs.img`), and that payload was not verified. For a group ISO, `--iso` checks each top-level directory of `combined.rootfs.sfs`, and unpacks a full root only when it has a receipt. Test: the combined group ISO case in `tests/bats/test-installer-medium.bats`.
