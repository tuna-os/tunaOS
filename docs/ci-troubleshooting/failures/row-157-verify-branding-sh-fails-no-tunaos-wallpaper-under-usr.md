---
symptom: "`verify-branding.sh` fails \"no TunaOS wallpaper under /usr/share/backgrounds\", \"missing /usr/share/ublue-os/image-info.json\" or \"no matching file under /usr/share/pixmaps\" on a NixOS image whose composefs `/usr` holds only `usr/lib/os-release`, `usr/lib/composefs/` and `usr/lib/bootc/install/` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))"
area: "boot"
legacy_row: 157
---

# `verify-branding.sh` fails "no TunaOS wallpaper under /usr/share/backgrounds", "missing …

**Symptom:** `verify-branding.sh` fails "no TunaOS wallpaper under /usr/share/backgrounds", "missing /usr/share/ublue-os/image-info.json" or "no matching file under /usr/share/pixmaps" on a NixOS image whose composefs `/usr` holds only `usr/lib/os-release`, `usr/lib/composefs/` and `usr/lib/bootc/install/` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))

**Measured cause:** The check named FHS paths. On a non-FHS base the assets live under `/run/current-system/sw/share` and the `XDG_DATA_DIRS` roots. `verify-base-contract.sh` needs no change: it asks `bootc` and `systemctl`, not paths.

**Fix:** `verify-branding.sh` resolves `/usr/share` globs through `share_resolve` (`/usr/share` first, then `XDG_DATA_DIRS`, then the system profile). Same approach as `tunaos_glob_exists` in `verify-desktop-experience.sh`. The runtime layer (`verify-branding-runtime.sh`) and the image-info reads in `verify-branding.sh` resolve `identity.env`, `identity-config.env`, `variant-identity.tsv`, `flatpak-remotes.expected` and `image-info.json` the same way (`tunaos_share`, `image_info_path`). `e2e-runtime-checks.sh` reads only `/etc` and `/proc` and a `test ! -w /usr/bin` that passes when the path is absent, so it needs no change. Regression: `tests/bats/test_branding_nonfhs.bats`, `tests/bats/test_branding_runtime.bats` (`tunaos_share` cases). Still open: a NixOS CI run of the suite.
