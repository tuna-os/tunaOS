---
symptom: "`io.tunaos.Install.Migrate` replies `copy` 0 and then `done` 100; the install bar stops at 20 % and jumps to 75 %"
area: "installer"
---

# The progress bar stands still while the live system moves to the disk (#6499)

## Symptom

`io.tunaos.Install.Migrate` replies `copy` 0 and then `done` 100; the install bar stops at 20 % and jumps to 75 %.

Measured in run 52712199307 (the replies) and in run 52772778008: `install_os` of `fishermand` goes from `overallPct` 20 to 75 with no
copy progress between. The install itself passes.

## Cause

`medium-migrate-varlink` read the copied bytes from `btrfs filesystem show --raw
/var`. That command opens every btrfs mount and exits 1 with `not a btrfs
filesystem: /usr` in the live session (measured in run 51563357760; see
`row-250-*.md`). The service turned the error into an empty string, so the poller
had no number, and no log line said so.

## Fix

The service asks the kernel with `BTRFS_IOC_FS_INFO` and `BTRFS_IOC_DEV_INFO` on
`/var`, which open only that file system, and logs one line when that fails. On a
real btrfs with a 3 GiB seed, a sprout and a target on loop devices (kernel 6.18),
the values during `btrfs device remove` were 13, 28, 42, 57, 71, 86 and 100 %.

btrfs allocates in chunks of up to 1 GiB, so the bar moves in steps, not
smoothly. The `btrfs_migrate` lane fails with fewer than three values between 0
and 100.
