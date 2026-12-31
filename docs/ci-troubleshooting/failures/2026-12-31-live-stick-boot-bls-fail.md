---
symptom: "no boot loader entries under /boot, /boot/efi, /efi or an unmounted ESP"
area: "branding"
---

# A tacklebox live stick fails boot.bls

**Symptom:** A `bonito:gnome` stick built by the Escape Hatch helper and booted from USB in a VM ends `verify-branding` with `TUNAOS_BRANDING_FAIL variant=bonito desktop=gnome failed=boot.bls` and "no boot loader entries under /boot, /boot/efi, /efi or an unmounted ESP" (tuna-os/escape-hatch#1050).

**Measured cause:** `check_boot_bls` in `verify-branding-runtime.sh` failed every boot with no entries, live media included. `is_live_boot` matched only `rd.live.image` and `root=live:`, and tacklebox sticks boot with `root=tbox:CDLABEL=... tacklebox.live.squashimg=...`.

**Fix:** `is_live_boot` also matches `root=tbox:` and `tacklebox.live.*`, and a live boot with no entries records `skip`. An installed boot with no entries still fails. Proven by bats only; a stick from a new image is not run.
