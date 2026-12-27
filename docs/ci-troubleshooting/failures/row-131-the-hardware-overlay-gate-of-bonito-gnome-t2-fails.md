---
symptom: "The `Hardware overlay gate` of `bonito:gnome-t2` fails with `FAIL packages: added 'alsa-ucm iwd libell … t2linux-release t2linux-scripts tiny-dfr' (profile: 'iwd t2linux-release')`. The labels, inventory, kargs and initramfs checks pass (run 47014083615)"
area: "boot"
legacy_row: 131
---

# The `Hardware overlay gate` of `bonito:gnome-t2` fails with …

**Symptom:** The `Hardware overlay gate` of `bonito:gnome-t2` fails with `FAIL packages: added 'alsa-ucm iwd libell … t2linux-release t2linux-scripts tiny-dfr' (profile: 'iwd t2linux-release')`. The labels, inventory, kargs and initramfs checks pass (run 47014083615)

**Measured cause:** `scripts/verify-hardware-overlay.sh` required the added `rpm -qa` names to equal the profile packages. dnf also installs what they require and recommend. `t2linux-release` requires `t2linux-audio` and `t2linux-config` and recommends `tiny-dfr`, `t2fanrd` and `t2linux-scripts`. `iwd` requires `libell` by soname

**Fix:** The gate follows Requires and Recommends inside the image from the profile packages through the added packages (#5360). An added package that it cannot reach still fails, and a profile package that is not installed fails. `tests/test_hardware_overlay_gate.py` runs this walk with a fake `rpm`
