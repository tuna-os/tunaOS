---
symptom: "entry has no options line"
area: "installer"
---

# The live entry of a sealed UKI loses its live arguments

**Symptom:** `entry has no options line` (image-installer run 46968777722, `icefish:gnome`).

**Measured cause:** bootc writes `uki PATH`, not `efi PATH`, when the systemd of the image is 258 or later (bootc `parsers/bls_config.rs`, `EFIKey::for_bootloader`). `add-live-entry.sh` looked for `efi` only and took the Type #1 path. It also wrote the addon to `<uki>.d/`, but systemd-stub reads `<uki>.extra.d/` (systemd `src/boot/util.c`, `get_extra_dir`), so `tunaos.live` and `root=UUID=` would not reach the kernel.

**Fix:** `add-live-entry.sh` takes both keys and writes the addon to `boot.efi.extra.d/`. The bats case "add-live-entry keeps a sealed UKI's command line" runs both keys.
