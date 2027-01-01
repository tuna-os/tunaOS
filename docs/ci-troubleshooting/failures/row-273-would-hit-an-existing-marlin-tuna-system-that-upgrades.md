---
symptom: "Would hit an existing `marlin:tuna` system that upgrades to an image with `sssd`: no `/var/lib/sss`, and `sssd` cannot run `sssd_pam` (found in review of [#6219](https://github.com/tuna-os/tunaOS/pull/6219) from the Arch `sssd` 2.13.3-1 package, not seen on a machine)"
area: "build"
legacy_row: 273
---

# Would hit an existing `marlin:tuna` system that upgrades to an image with `sssd`: no …

**Symptom:** Would hit an existing `marlin:tuna` system that upgrades to an image with `sssd`: no `/var/lib/sss`, and `sssd` cannot run `sssd_pam` (found in review of [#6219](https://github.com/tuna-os/tunaOS/pull/6219) from the Arch `sssd` 2.13.3-1 package, not seen on a machine)

**Measured cause:** bootc fills `/var` from the image at first install only, and the package tmpfiles rules do not create the directories. `sssd_pam` and three helpers are `0750 root:sssd` in `/usr`, while an upgraded system allocates the `sssd` gid again

**Fix:** `tmpfiles.d/tunaos-sssd.conf` declares the directories, and `tuna-sssd.sysusers` pins uid and gid 780 before the package is installed. When a package adds files owned by a system group or ships `/var` directories, check both
