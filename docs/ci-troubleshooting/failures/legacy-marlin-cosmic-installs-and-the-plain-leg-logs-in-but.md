---
symptom: "marlin:cosmic installs and the plain leg logs in, but the LUKS leg fails: `strict luks cold boot asked for the passphrase on the text console, not the branded Plymouth prompt`; the frame is the console `[ OK ] Started Show Plymouth Boot Screen` then `Please enter passphrase for disk root:` (iso-builder run [43547296789](https://github.com/tuna-os/iso-builder/actions/runs/43547296789))"
area: "installer"
---

# marlin:cosmic installs and the plain leg logs in, but the LUKS leg fails …

**Symptom:** marlin:cosmic installs and the plain leg logs in, but the LUKS leg fails: `strict luks cold boot asked for the passphrase on the text console, not the branded Plymouth prompt`; the frame is the console `[ OK ] Started Show Plymouth Boot Screen` then `Please enter passphrase for disk root:` (iso-builder run [43547296789](https://github.com/tuna-os/iso-builder/actions/runs/43547296789))

**Measured cause:** `plymouth-set-theme.sh` wrote the `splash` karg only for Debian-family, openSUSE and Gentoo images. Arch has no installer default to carry the karg into bootc. plymouthd starts in the initramfs but stays in text mode without `splash` or `rhgb` (the same cause as grouper and guppy). [INFERENCE] for Arch: the karg is the one difference from the passing bases; the rebuilt image's run will confirm.

**Fix:** The splash decision also fires when `/usr/lib/os-release` says `ID` or `ID_LIKE` is `arch`. It writes `/usr/lib/bootc/kargs.d/10-tunaos-plymouth-splash.toml`. Guarded by `tests/bats/test_plymouth_themes.bats`.
