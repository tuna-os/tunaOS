---
symptom: "A live ISO copied to a Ventoy disk (ISO mode) starts its GRUB menu, then an emergency shell says `/dev/disk/by-uuid/<root> does not exist` ([run 51750266554](https://github.com/tuna-os/tunaOS/actions/runs/51750266554), [run 51759453319](https://github.com/tuna-os/tunaos/actions/runs/51759453319), `yellowfin:gnome`, [#5908](https://github.com/tuna-os/tunaos/issues/5908))"
area: "installer"
legacy_row: 285
---

# A live ISO copied to a Ventoy disk (ISO mode) starts its GRUB menu, then an emergency …

**Symptom:** A live ISO copied to a Ventoy disk (ISO mode) starts its GRUB menu, then an emergency shell says `/dev/disk/by-uuid/<root> does not exist` ([run 51750266554](https://github.com/tuna-os/tunaOS/actions/runs/51750266554), [run 51759453319](https://github.com/tuna-os/tunaos/actions/runs/51759453319), `yellowfin:gnome`, [#5908](https://github.com/tuna-os/tunaos/issues/5908))

**Measured cause:** Inferred, not measured in the guest: the initrd gets no disc and no mapped device, so the root stays inside the ISO file on the exFAT partition. The evidence has the serial log and screenshots only

**Fix:** `90medium-sr0` now runs `medium-exfat.sh`, which loop-attaches the ISO that holds the root. The `ventoy-iso` lane passes in [run 51830299946](https://github.com/tuna-os/tunaOS/actions/runs/51830299946) (`yellowfin:gnome`). Its logs do not show how the root was found, so the guest-side cause stays inferred
