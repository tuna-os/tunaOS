---
symptom: "`'overlay' is not supported over overlayfs, a mount_program is required`"
area: "general"
legacy_row: 10
---

# `'overlay' is not supported over overlayfs, a mount_program is required`

**Symptom:** `'overlay' is not supported over overlayfs, a mount_program is required`

**Root cause:** The live squash's own rootfs is overlayfs (squashfs+tmpfs); containers/storage's default `overlay` driver can't nest a second overlay mount on that without a userspace mount_program

**Fix:** Added `fuse-overlayfs` package + `mount_program = "/usr/bin/fuse-overlayfs"` in `/etc/containers/storage.conf`, written by `customize-live.sh` into the live squash (mirrors `projectbluefin/dakota-iso`'s non-composefs storage.conf, `projectbluefin/iso` commit `34fe6659`)
