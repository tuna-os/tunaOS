---
symptom: "`skipjack` desktop cells fail with `selinux-home: FAIL: /home/tunaos-check/.ssh/authorized_keys resolves to /home/tunaos-check/.ssh/authorized_keys, which no home rule matches (default_t)` after a `dnf upgrade` in the build. The `base` flavor has no such gate and builds."
area: "desktop"
legacy_row: 257
---

# `skipjack` desktop cells fail with …

**Symptom:** `skipjack` desktop cells fail with `selinux-home: FAIL: /home/tunaos-check/.ssh/authorized_keys resolves to /home/tunaos-check/.ssh/authorized_keys, which no home rule matches (default_t)` after a `dnf upgrade` in the build. The `base` flavor has no such gate and builds.

**Measured cause:** The upgrade moved `selinux-policy-targeted` 42.1.28 to 42.1.30, and the packaged `file_contexts.subs_dist` replaced the compose's copy, which ends with `/home /var/home`. The same upgrade reset `kernel/install.conf` and `tmpfiles.d/provision.conf` and brought back removed `grub2` files (PR #6155, reproduced on the pinned base).

**Fix:** `build_scripts/lib/base-edits.sh` records `rpm -Va` before the upgrade and makes the lost edits again. `10-base-packages.sh` then runs `selinux-home-labels.sh` and its verify script, for the `base` flavor too.
