---
symptom: "bonito-rawhide:cosmic installs and both legs log in, but the LUKS cold-boot gate reports `prompt_observed_unbranded`; the frame is verbose kernel and systemd text, then `Please enter passphrase for disk root::` (iso-builder run [43592033502](https://github.com/tuna-os/iso-builder/actions/runs/43592033502)). bonito-rawhide:gnome passed the same gate with a dragon splash (run 43584675354)"
area: "installer"
---

# bonito-rawhide:cosmic installs and both legs log in, but the LUKS cold-boot gate reports …

**Symptom:** bonito-rawhide:cosmic installs and both legs log in, but the LUKS cold-boot gate reports `prompt_observed_unbranded`; the frame is verbose kernel and systemd text, then `Please enter passphrase for disk root::` (iso-builder run [43592033502](https://github.com/tuna-os/iso-builder/actions/runs/43592033502)). bonito-rawhide:gnome passed the same gate with a dragon splash (run 43584675354)

**Measured cause:** Fedora and EL images carried no splash karg. `rhgb quiet` came from fisherman, which once added it to every boot entry and now adds it only when the image catalog or recipe turns on `extras.bootSplash`. The cosmic installer bundle (sha256:4170e55b...) is the newer fisherman; the gnome bundle is older. The initramfs was fine: `verify-plymouth-initramfs.sh` printed `TUNAOS_PLYMOUTH_OK theme=dragon` in the build log. [INFERENCE] why the new fisherman skipped the karg for this image: the installer log was not captured.

**Fix:** `plymouth-set-theme.sh` writes `/usr/lib/bootc/kargs.d/10-tunaos-plymouth-splash.toml` with `rhgb` and `quiet` on Fedora and EL images, so the karg no longer depends on the installer. `tests/bats/test_plymouth_themes.bats` checks it. Rebuild the image and the live overlay, then rerun the cell.
