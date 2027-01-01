---
symptom: "A file written to `/var` in the live session of a btrfs seed medium is absent after the migration and the restart, although its sha256 was correct after the migration ([run 51502784899](https://github.com/tuna-os/tunaOS/actions/runs/51502784899), [#4908](https://github.com/tuna-os/tunaOS/issues/4908))"
area: "installer"
legacy_row: 251
---

# A file written to `/var` in the live session of a btrfs seed medium is absent after the …

**Symptom:** A file written to `/var` in the live session of a btrfs seed medium is absent after the migration and the restart, although its sha256 was correct after the migration ([run 51502784899](https://github.com/tuna-os/tunaOS/actions/runs/51502784899), [#4908](https://github.com/tuna-os/tunaOS/issues/4908))

**Measured cause:** The live `/var` was `/ostree/deploy/default/deploy/<checksum>.0/var`, and the installed one is `/ostree/deploy/default/var`. `medium-live-relabel-scope.service` bound `/sysroot/var` on itself in the initrd, so `/var` was a mount already and ostree's `var.mount` did nothing. Compare the `findmnt` text of `seed-sprout` with `mounts` of `seed-reboot`.

**Fix:** The unit skips that bind when `/run/medium-seed-zram` exists. In [run 51563357760](https://github.com/tuna-os/tunaOS/actions/runs/51563357760) the live `/var` was `/dev/zram1[/ostree/deploy/default/var]`, and the file had the same sha256 after the restart. Test: `test_a_btrfs_seed_boot_keeps_var_free_for_the_stateroot` in `tests/test_installer_medium_live_session.py`.
