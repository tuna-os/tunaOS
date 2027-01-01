---
symptom: "cannot find the disk under /dev/loop0, which holds the medium"
area: "installer"
---

# A seed medium that starts as a CD refuses to move to the disk (#6498)

## Symptom

Run 53068581342 (`bonito:gnome`, `boot=cdrom`, `btrfs_migrate`): `Run` answers
`NotSupported` with `cannot find the disk under /dev/loop0, which holds the medium`.
The same medium passes from USB (run 53067832964).

## Cause

The initrd attaches the CD as a loop device. Its own `/dev` mount is gone after the
switch to the real root, so `loop/backing_file` names the path below that mount:
`/sr0`, not `/dev/sr0`. `findmnt -T /sr0` then exits 1. The same happens with an ISO
file on a stick. Measured with loop devices on kernel 6.18: attach through a bind
mount of `/dev`, unmount it lazily, and the file reads `/loop0`. The log of the run
does not show the value itself.

## Fix

`backing_device` in `medium-migrate-btrfs` and `medium-migrate-finish` looks for the
path below `/dev`, then asks `findmnt`, then takes the device number from `losetup -O
BACK-MAJ:MIN`. `fishermand` has the same lookup in its own repository.
