---
symptom: "A sibling installer cell boots its live medium and SSH answers, but live-boot fails with `no readiness stamp below $XDG_RUNTIME_DIR`; the serial console shows `kwin_wayland_wrapper: kwin_core: Failed to open /dev/dri/card0 device (Device or resource busy)` until the session ends and SDDM shows its greeter (tromso:kde, run 48676034357)."
area: "installer"
---

# A sibling installer cell boots its live medium and SSH answers, but live-boot fails with …

**Symptom:** A sibling installer cell boots its live medium and SSH answers, but live-boot fails with `no readiness stamp below $XDG_RUNTIME_DIR`; the serial console shows `kwin_wayland_wrapper: kwin_core: Failed to open /dev/dri/card0 device (Device or resource busy)` until the session ends and SDDM shows its greeter (tromso:kde, run 48676034357).

**Measured cause:** The image aliases `autovt@.service` to `kmsconvt@.service`. kmscon holds `/dev/dri/card0` for the VT of the autologin session, so kwin of the live session cannot open the DRM device.

**Fix:** `medium-live-setup` masks `kmsconvt@.service` with `--runtime` on a live boot, as tuna-os/tromso's own live ISO does ([#5678](https://github.com/tuna-os/tunaOS/pull/5678)).
