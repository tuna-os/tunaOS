---
symptom: "tromso:kde still fails live-boot with `no readiness stamp` after #5685: both lanes log `error: GPG: Unable to export keys: GPGME: No data` from `medium-live-installer` and `flatpak-appstream-refresh` (image-installer run 48735225295)"
area: "installer"
---

# tromso:kde still fails live-boot with `no readiness stamp` after #5685: both lanes log …

**Symptom:** tromso:kde still fails live-boot with `no readiness stamp` after #5685: both lanes log `error: GPG: Unable to export keys: GPGME: No data` from `medium-live-installer` and `flatpak-appstream-refresh` (image-installer run 48735225295)

**Measured cause:** The live session's `/var/lib/flatpak` is the live image's own store (the frontend's, `xa.pinned` set, no FlatPark remote, no `xa.applied-remotes`), not the store bake-flatpaks.sh fills, so the image's flatpak still adds FlatPark at a 2011 clock and gpg refuses its 2026 key

**Fix:** `installer-medium/live-flatpak-remotes.sh`, run by Containerfile.live, applies the image's remotes.d to the live store at build time ([#5689](https://github.com/tuna-os/tunaOS/pull/5689))
