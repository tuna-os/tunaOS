---
symptom: "Ventoy shows `The size of the iso file \"16795058688\" is invalid. File corrupted ?` in ISO mode and in GRUB2 mode, and the live system does not start (`Hybrid medium third-party tools`, [run 51691625326](https://github.com/tuna-os/tunaOS/actions/runs/51691625326), [#5908](https://github.com/tuna-os/tunaOS/issues/5908))"
area: "installer"
legacy_row: 278
---

# Ventoy shows `The size of the iso file "16795058688" is invalid. File corrupted ?` in ISO …

**Symptom:** Ventoy shows `The size of the iso file "16795058688" is invalid. File corrupted ?` in ISO mode and in GRUB2 mode, and the live system does not start (`Hybrid medium third-party tools`, [run 51691625326](https://github.com/tuna-os/tunaOS/actions/runs/51691625326), [#5908](https://github.com/tuna-os/tunaOS/issues/5908))

**Measured cause:** The hybrid medium was 512 bytes more than a multiple of 2048. Ventoy 1.1.19 (`INSTALL/grub/grub.cfg`, `iso_common_menuentry`) refuses such a file when its size differs from the ISO 9660 volume size. The harness saw only `guest sshd never answered`; the screenshot showed the message.

**Fix:** `installer-medium/repart/pad-sector.sh` pads the medium to 2048 bytes and moves the backup GPT to the new end; `verify-hybrid.sh` refuses any other size. Test: `tests/regressions/test_issue_5908_the_medium_is_whole_cd_sectors.py`. Run [51750266554](https://github.com/tuna-os/tunaOS/actions/runs/51750266554) shows that the padded medium no longer gets the message.
