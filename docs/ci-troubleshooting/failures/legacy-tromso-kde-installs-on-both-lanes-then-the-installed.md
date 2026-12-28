---
symptom: "tromso:kde installs on both lanes, then the installed system asks for the LUKS passphrase on first boot (crypttab has `tpm2-device=auto`, the root has a tpm2 slot) and the harness types the recovery key; the installed initramfs's dracut log reads `Arguments: --no-hostonly --add 'bootc' --omit 'tpm2-tss' --kver '7.3.7'` (image-installer run 48740689074)"
area: "installer"
---

# tromso:kde installs on both lanes, then the installed system asks for the LUKS passphrase …

**Symptom:** tromso:kde installs on both lanes, then the installed system asks for the LUKS passphrase on first boot (crypttab has `tpm2-device=auto`, the root has a tpm2 slot) and the harness types the recovery key; the installed initramfs's dracut log reads `Arguments: --no-hostonly --add 'bootc' --omit 'tpm2-tss' --kver '7.3.7'` (image-installer run 48740689074)

**Measured cause:** The installed system boots the medium's initramfs. tromso has no `tpm2` binary, so `live-dracut-omit.sh` omitted dracut's tpm2-tss (tunaOS#5327), and nothing else put the TPM2 token plugin or the tss2 libraries in. tromso has both in `/usr/lib/x86_64-linux-gnu` (probe run 48754273660), which `73tunaos-tpm2`'s check() did not search, and the module is installed only on tunaOS-built images

**Fix:** tunaOS#5690: `Containerfile.live` installs `73tunaos-tpm2` from a build context when the image lacks it; `live-dracut-omit.sh` adds `--add tunaos-tpm2` where the image has the token plugin and no `tpm2` binary; the module searches and installs from `/usr/lib/*-linux-gnu`; the dracut step fails unless the initramfs then lists the plugin and all six libtss2 libraries (esys, mu, rc, sys, tctildr, tcti-device)
