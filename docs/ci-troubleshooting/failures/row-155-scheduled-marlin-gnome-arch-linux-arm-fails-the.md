---
symptom: "Scheduled `marlin:gnome` (Arch Linux ARM) fails the desktop stage with `webkitgtk-6.0-2.54.3-1-aarch64` returning 404 from the mirror, and all three whole-build retries fail the same way ([#5369](https://github.com/tuna-os/tunaOS/issues/5369))"
area: "desktop"
legacy_row: 155
---

# Scheduled `marlin:gnome` (Arch Linux ARM) fails the desktop stage with …

**Symptom:** Scheduled `marlin:gnome` (Arch Linux ARM) fails the desktop stage with `webkitgtk-6.0-2.54.3-1-aarch64` returning 404 from the mirror, and all three whole-build retries fail the same way ([#5369](https://github.com/tuna-os/tunaOS/issues/5369))

**Measured cause:** The pacman sync db baked into the base image is older than the mirror. Arch Linux ARM removes superseded packages, so the db still names a version the mirror no longer carries. Retrying the same transaction cannot help

**Fix:** `install-desktop.sh` runs `pacman -Syyu --noconfirm` and retries the desktop install once after a failed transaction (never a bare `-Sy`, which is a partial upgrade). `tests/bats/test_pacman_stale_db_retry.bats` runs the real retry block against a stub pacman
