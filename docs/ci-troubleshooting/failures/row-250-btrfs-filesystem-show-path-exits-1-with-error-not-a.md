---
symptom: "`btrfs filesystem show PATH` exits 1 with `ERROR: not a btrfs filesystem: /usr` and `ERROR: not a valid btrfs filesystem: /sysroot`, while `findmnt` shows `/sysroot` as btrfs. The `seed-reboot` record then says that the root has no device and is not on the LUKS volume ([run 51502784899](https://github.com/tuna-os/tunaOS/actions/runs/51502784899), [#4908](https://github.com/tuna-os/tunaOS/issues/4908))"
area: "boot"
legacy_row: 250
---

# `btrfs filesystem show PATH` exits 1 with `ERROR: not a btrfs filesystem: /usr` and …

**Symptom:** `btrfs filesystem show PATH` exits 1 with `ERROR: not a btrfs filesystem: /usr` and `ERROR: not a valid btrfs filesystem: /sysroot`, while `findmnt` shows `/sysroot` as btrfs. The `seed-reboot` record then says that the root has no device and is not on the LUKS volume ([run 51502784899](https://github.com/tuna-os/tunaOS/actions/runs/51502784899), [#4908](https://github.com/tuna-os/tunaOS/issues/4908))

**Measured cause:** The command does not open only `PATH`. `btrfs_scan_kernel()` in btrfs-progs opens each btrfs line of `/proc/self/mounts` and stops at the first one that is not btrfs when it opens it. `/usr` had such a line, with another file system on top. That the medium-only sysext was on top is a hypothesis: the artifact does not list the mounts of `/usr`.

**Fix:** Read the devices with `btrfs device stats PATH`, which opens only `PATH`; a missing device has the name `devid:N`. `run_e2e.py`, `migrate_probe.sh` and `medium-migrate-finish` do this. Tests: `test_a_failed_btrfs_show_is_not_judged` in `tests/test_installer_e2e_harness.py` and `tests/test_installer_medium_migrate_finish.py`.
