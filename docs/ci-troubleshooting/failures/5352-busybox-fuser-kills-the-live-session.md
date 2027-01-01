---
symptom: "the live session ends right after fishermand runs fuser -km /dev/vda"
area: "installer"
---

# Busybox fuser kills the live session at the Install press

**Symptom:** On a wolffish medium, the live session ends right after fishermand runs fuser -km /dev/vda.
Userspace starts again, the target disk stays empty and no install starts
(image-installer run 53036475043, `wolffish:xfce`, USB and CD).

**Measured cause:** Since tuna-os/fisherman#604, `fishermand` ran `fuser -km <disk>`
before it erased the disk. Wolfi has no psmisc, only the busybox `fuser`. For a
block device it compares the device number of the file system that holds the
file. `/dev/vda` and `/dev/null` are both on devtmpfs, so it matches every
process that has `/dev/null` open, and `-k` kills them all: the desktop, SSH and
`fishermand` itself.

**Fix:** tuna-os/fisherman#624 finds the users of the disk in `/proc` and has the
regression tests. `fisherman_ref` in `tunaos.toml` names a commit that has it.
With the fix, runs 53092339759 (GNOME) and 53092341522 (XFCE) passed stages 1 to
6 on USB and CD.
