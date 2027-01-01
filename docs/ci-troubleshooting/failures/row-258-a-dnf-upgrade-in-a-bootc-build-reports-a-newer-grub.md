---
symptom: "A `dnf upgrade` in a bootc build reports a newer GRUB than the image installs: `rpm -q grub2-efi-x64` says 2.12-61, `/usr/lib/bootupd/updates/EFI.json` says 2.12-58, and bootupd offers no update (review of PR #6155, [#6085](https://github.com/tuna-os/tunaos/issues/6085))"
area: "boot"
legacy_row: 258
---

# A `dnf upgrade` in a bootc build reports a newer GRUB than the image installs …

**Symptom:** A `dnf upgrade` in a bootc build reports a newer GRUB than the image installs: `rpm -q grub2-efi-x64` says 2.12-61, `/usr/lib/bootupd/updates/EFI.json` says 2.12-58, and bootupd offers no update (review of PR #6155, [#6085](https://github.com/tuna-os/tunaos/issues/6085))

**Measured cause:** The compose made the bootupd payload, and nothing in the build makes it again. The new `grubx64.efi` goes to `/boot/efi`, which the base does not have, so it does not stay. `selinux-policy` is the same kind: its new modules go to `/var/lib/selinux`, but the base's store is `/etc/selinux`. Read on the pinned `centos-bootc:stream10`. Since #6079, `build_scripts/selinux-policy-store.sh` moves those modules into the store and compiles them, so `selinux-policy` is no longer held.

**Fix:** The Skipjack upgrade excludes `grub2*` and `shim*`, like `kernel*`, and the build fails if one of them changes. They update with a newer base image. `selinux-policy*` was excluded too until #6079; it is now upgraded, and `selinux-policy-store.sh` and `checks/verify-selinux-policy-store.sh` run after the upgrade. Test: `test_a_moved_held_package_or_a_failed_upgrade_fails_the_build`.
