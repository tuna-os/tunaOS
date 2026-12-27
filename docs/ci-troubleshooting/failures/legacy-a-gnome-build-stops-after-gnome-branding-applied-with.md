---
symptom: "A GNOME build stops after `GNOME branding applied:` with `FAIL: gnome-initial-setup profile reads accent-color=…, want '<accent>'` or `FAIL: Ubuntu Initial Setup pages not skipped by …vendor.conf`, then `TUNAOS_INITIAL_SETUP_FAIL`"
area: "desktop"
---

# A GNOME build stops after `GNOME branding applied:` with …

**Symptom:** A GNOME build stops after `GNOME branding applied:` with `FAIL: gnome-initial-setup profile reads accent-color=…, want '<accent>'` or `FAIL: Ubuntu Initial Setup pages not skipped by …vendor.conf`, then `TUNAOS_INITIAL_SETUP_FAIL`

**Measured cause:** GDM starts Initial Setup with `DCONF_PROFILE=gnome-initial-setup` (gdm-launch-environment.c). The packaged profile is `user-db:user` plus a file-db, so the schema default colours the Next pill: slate on bonito (`zz0-bluefin-modifications` override), olive Yaru "sage" on grouper (run 42318386139, #4408). Ubuntu's build adds Ubuntu Pro and other Ubuntu pages (run 42374980522). A new gnome-initial-setup package can rename its profile, or an /etc vendor.conf can replace the skip list.

**Fix:** `gnome-set-branding.sh` writes `/etc/dconf/profile/gnome-initial-setup` with `system-db:gnome-initial-setup`, and the `skip=` list in `/etc/gnome-initial-setup/vendor.conf`. Read the profile the package installs (`/usr/share/dconf/profile/`) and the page ids in its `gnome-initial-setup.c`. Update `UBUNTU_GIS_PAGES` and the check's `UBUNTU_PAGES` together. Bats: `test_gnome_initial_setup.bats`.
