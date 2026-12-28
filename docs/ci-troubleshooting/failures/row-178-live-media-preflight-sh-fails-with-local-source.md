---
symptom: "`live-media-preflight.sh` fails with `local_source_unavailable` on an ISO without `media-input.json` ([#4904](https://github.com/tuna-os/tunaOS/issues/4904))"
area: "installer"
legacy_row: 178
---

# `live-media-preflight.sh` fails with `local_source_unavailable` on an ISO without …

**Symptom:** `live-media-preflight.sh` fails with `local_source_unavailable` on an ISO without `media-input.json` ([#4904](https://github.com/tuna-os/tunaOS/issues/4904))

**Measured cause:** fisherman checks the `live-iso-mode` marker, which `customize-live.sh` writes on every live ISO, before it checks the disk. With the marker and no receipt it stops before it hashes a blob. `tacklebox build` writes no receipt, so the iso-e2e dev ISO and the per-cell ISOs of `reusable-build-artifacts.yml` have none.

**Fix:** The script prints `not run: no media-input.json receipt` and exits 0 without calling fisherman. It is not a pass: `--iso` checks only that the rootfs and store images are present and complete, and the blobs of the offline payload are not verified. An ISO with a receipt still runs the strict check.
