---
symptom: "Ventoy GRUB2 mode does not start the live session of the hybrid medium: `No bootfile found for UEFI!`. The harness sees only `guest sshd never answered` (`Hybrid medium third-party tools`, [run 51750266554](https://github.com/tuna-os/tunaOS/actions/runs/51750266554), [#5908](https://github.com/tuna-os/tunaOS/issues/5908)). For the ISO mode emergency shell of the same run, see row 285"
area: "installer"
legacy_row: 279
---

# Ventoy GRUB2 mode does not start the live session of the hybrid medium …

**Symptom:** Ventoy GRUB2 mode does not start the live session of the hybrid medium: `No bootfile found for UEFI!`. The harness sees only `guest sshd never answered` (`Hybrid medium third-party tools`, [run 51750266554](https://github.com/tuna-os/tunaOS/actions/runs/51750266554), [#5908](https://github.com/tuna-os/tunaOS/issues/5908)). For the ISO mode emergency shell of the same run, see row 285

**Measured cause:** Ventoy 1.1.19 runs its own GRUB in this mode and reads `grub.cfg` from fixed ISO 9660 paths, and the medium had `EFI/<vendor>/grub.cfg` only (still so in run 51861539515 on `main`)

**Fix:** For GRUB cells, `iso-grub-stub.py` also writes `EFI/BOOT/GRUB.CFG`, which loads `EFI/tunaos-live/ventoy.cfg` off the ESP (written by `add-live-entry.sh`). The `ventoy-grub2` lane passes in [run 51895347639](https://github.com/tuna-os/tunaOS/actions/runs/51895347639) (`yellowfin:gnome`, head `119735e77` of PR #6290). The lane is no longer in `KNOWN_FAILURES`, so a failure fails the job. Read the pictures and `serial-*.log` in the `hybrid-third-party` artifact
