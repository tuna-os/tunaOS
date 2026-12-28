---
symptom: "Every skipjack cell of the image installer fails, and `wahoo:cosmic` too (run 46703632252). fishermand logs `postfix: medium carries a machine-id (e524ac88…); it is not pristine`. `skipjack:gnome` rev 97bb797 has `e524ac88eb1a4d4fa16786a1f24e1333` in `/etc/machine-id` and a `/var/lib/dbus/machine-id`"
area: "installer"
legacy_row: 119
---

# Every skipjack cell of the image installer fails, and `wahoo:cosmic` too (run …

**Symptom:** Every skipjack cell of the image installer fails, and `wahoo:cosmic` too (run 46703632252). fishermand logs `postfix: medium carries a machine-id (e524ac88…); it is not pristine`. `skipjack:gnome` rev 97bb797 has `e524ac88eb1a4d4fa16786a1f24e1333` in `/etc/machine-id` and a `/var/lib/dbus/machine-id`

**Measured cause:** The `%post` of the EL10 `systemd` package runs `systemd-machine-id-setup`. The build upgrades systemd 257-35 to 257-37.el10, so the scriptlet writes an id over the empty file of `centos-bootc:stream10`. `99-cleanup.sh` reset the id on apt only (tunaOS#5103). The desktop stages also install packages after `99-cleanup.sh`

**Fix:** tunaOS#5258: `99-cleanup.sh` runs `checks/pristine-machine-id.sh` for every package manager. `Containerfile.final` runs it again after the last package install of every variant, and `scripts/verify-image-machine-id.sh` reads the finished image. A dnf image keeps an empty file, because `uninitialized` starts a first-boot preset pass (section 10). The check also removes `/var/lib/dbus/machine-id`
