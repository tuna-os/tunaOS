---
symptom: "`bonito:xfce` installs, but the installed system starts `gdm.service` and `lightdm.service` at 6.6 s. lightdm exits with status 1 at 60.6 s and the desktop-status stage fails (image-installer run 46703632252). Or a desktop build stops with `ERROR: install-desktop: the manifest display manager is <dm>, but display-manager.service already points at <other>.service`"
area: "installer"
legacy_row: 120
---

# `bonito:xfce` installs, but the installed system starts `gdm.service` and …

**Symptom:** `bonito:xfce` installs, but the installed system starts `gdm.service` and `lightdm.service` at 6.6 s. lightdm exits with status 1 at 60.6 s and the desktop-status stage fails (image-installer run 46703632252). Or a desktop build stops with `ERROR: install-desktop: the manifest display manager is <dm>, but display-manager.service already points at <other>.service`

**Measured cause:** The manifest named one display manager and the distro packaging had pointed `display-manager.service` at another. `systemctl enable gdm.service` failed (build job 141910005064: `_TD_DM=gdm`, alias at lightdm), and `install-desktop.sh` then linked gdm into `graphical.target.wants` anyway. `40-services.sh` (#5169) runs in base-no-de, before gdm is installed, so it is not the last writer

**Fix:** tunaOS#5257: the Fedora XFCE profile names lightdm and does not install gdm. `install-desktop.sh` stops the build when `tunaos_dm_alias_holder` names a different display manager. If the error recurs, set the right `display_manager` for that base in `tunaos.toml`, or resolve the name in the DM block as for plasmalogin and cosmic-greeter. Do not remove the check
