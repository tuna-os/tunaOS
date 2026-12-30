---
symptom: "mount: /var/mnt/fisherman-target: unknown filesystem type 'btrfs'"
area: "installer"
---

# wahoo: `mount: unknown filesystem type 'btrfs'` after a good `mkfs.btrfs`

**Symptom.** `luks-e2e.yml` run 52650008374 (`wahoo:gnome`, `allow_btrfs=true`)
exits 3. The serial log has:

```
+ mkfs.btrfs -f -L root /dev/mapper/fisherman-root
WARNING: failed to open /dev/btrfs-control, skipping device registration: No such file or directory
+ mount -t btrfs -o compress=zstd:1 /dev/mapper/fisherman-root /mnt/fisherman-target
mount: /var/mnt/fisherman-target: unknown filesystem type 'btrfs'.
fisherman: fatal: mounting root: ... exit status 32
```

The `live-desktop` screen checkpoint also failed. It is not the cause of exit 3.

**Cause.** The pinned `eln-bootc` image (kernel
`7.5.0-0.rc0.261221g64d0b2eb8742.60.eln161`) has `CONFIG_BTRFS_FS=m` and an
empty `kernel/fs/btrfs/` directory. `modules.dep` names no btrfs module. Koji
`listRPMFiles` for that build, and for `...261223g204d9a62039b.1.eln161`, puts
`internal/fs/btrfs/btrfs.ko.xz` in `kernel-modules-internal` only. No
`kernel-modules-internal` is in the ELN BaseOS, AppStream, CRB or Extras repos.
A static check of the config and of `btrfs-progs` passes and misses this.

**Fix.** wahoo keeps xfs: the installer probe no longer treats `ID=eln` as
Fedora-like, and `installer_medium.is_el10` (the xfs rule) matches `eln-bootc`.
Test: `tests/regressions/test_issue_6331_wahoo_has_no_btrfs.py`.

**To check a base for btrfs**, look for the module file in the image
(`find /usr/lib/modules -name 'btrfs.ko*'`), not only for the config option or
the directory.
