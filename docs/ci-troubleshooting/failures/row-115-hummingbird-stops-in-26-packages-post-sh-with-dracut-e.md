---
symptom: "`hummingbird` stops in `26-packages-post.sh` with `dracut[E]: Module 'tpm2-tss' cannot be installed.` (job 141641429962). Without the drop-in, the installed system asks for the LUKS passphrase"
area: "boot"
legacy_row: 115
---

# `hummingbird` stops in `26-packages-post.sh` with …

**Symptom:** `hummingbird` stops in `26-packages-post.sh` with `dracut[E]: Module 'tpm2-tss' cannot be installed.` (job 141641429962). Without the drop-in, the installed system asks for the LUKS passphrase

**Measured cause:** dracut's `tpm2-tss` check needs the `tpm2` binary. Hummingbird ships the systemd TPM2 token plugin and no `tpm2-tools`

**Fix:** Where `/usr/bin/tpm2` is absent, `26-packages-post.sh` adds `build_scripts/dracut/73tunaos-tpm2`. This module installs the token plugin and the tss2 libraries. `checks/verify-initramfs-tpm2.sh` then reads the initramfs
