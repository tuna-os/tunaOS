---
symptom: "Image installer, GRUB cell, CD-ROM lane: the screen stops at `grub>` (every run before #4970)"
area: "installer"
---

# Image installer, GRUB cell, CD-ROM lane: the screen stops at `grub>` (every run before …

**Symptom:** Image installer, GRUB cell, CD-ROM lane: the screen stops at `grub>` (every run before #4970)

**Measured cause:** The signed GRUB takes `(cd0)/EFI/<vendor>` as its prefix, and the ISO 9660 file system of `systemd-repart --el-torito` is empty. GRUB does read the GPT of the disc: `ls` lists `(cd0,gpt1)` and `(cd0,gpt2)`

**Fix:** `repart/iso-grub-stub.py` writes `EFI/<vendor>/grub.cfg` into the ISO 9660 file system, which goes on with the ESP
