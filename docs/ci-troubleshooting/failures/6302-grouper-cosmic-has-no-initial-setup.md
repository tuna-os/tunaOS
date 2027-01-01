---
symptom: "image-installer installer-pages is unverified, 'the language page is unverified: cosmic-initial-setup does not run' (grouper:cosmic, run 51796566060, job 160130008715)"
area: "installer"
---

# grouper:cosmic has no first-run wizard

**Symptom:** image-installer installer-pages is unverified, 'the language page is unverified: cosmic-initial-setup does not run' (grouper:cosmic, run 51796566060, job 160130008715). The run was on commit b0485d898 and both the usb and cdrom lanes reported it.

**Measured cause:** `[desktops.cosmic.packages.apt]` in `tunaos.toml` did not name `cosmic-initial-setup`. apt installs with `--no-install-recommends`, and in the `ppa:hepp3n/cosmic-epoch` package index (resolute and stonking) `cosmic-session` neither depends on nor recommends it.

**Fix:** `cosmic-initial-setup` is in the apt `required` list, which grouper:cosmic and stingray:cosmic use. `tests/bats/test_cosmic_apt_package_names.bats` requires it. The language page on a booted image is unproven until an image-installer run of a rebuilt image records it.
