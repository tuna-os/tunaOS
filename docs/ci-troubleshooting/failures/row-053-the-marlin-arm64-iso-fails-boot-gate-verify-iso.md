---
symptom: "The **marlin arm64** ISO fails `Boot gate: verify ISO readiness` with `readiness marker not seen within 900s` and a blank screen, every night; amd64 marlin and every other arm64 ISO pass (run 36075112992)"
area: "installer"
legacy_row: 53
---

# The marlin arm64 ISO fails `Boot gate: verify ISO readiness` with …

**Symptom:** The **marlin arm64** ISO fails `Boot gate: verify ISO readiness` with `readiness marker not seen within 900s` and a blank screen, every night; amd64 marlin and every other arm64 ISO pass (run 36075112992)

**Root cause:** **Arch Linux ARM's `linux-aarch64` cannot mount zstd squashfs, and tacklebox writes only zstd.** `serial.log`: `mount: /run/rootfsbase: fsconfig() failed: Filesystem uses "zstd" compression. This is not supported.` 165 times, then `A start job is running for dracut initqueue hook (20min …)`. The ALARM kernel config has `# CONFIG_SQUASHFS_ZSTD is not set` (XZ is `=y`). tacklebox's `live.go` hard-codes `-comp zstd`, and a `return` at the top level of `tbox-live-root.sh` turns the mount failure into an endless retry instead of a fast failure

**Fix:** `scripts/build-iso-tacklebox.sh` reads the image's kernel (`/usr/lib/modules/*/pkgbase` or a `*-aarch64-ARCH` module directory). For a kernel listed in `scripts/lib/squashfs-compat.sh`, it installs a `mksquashfs` wrapper in `/usr/local/bin` for the build, which rewrites `-comp zstd` to `xz`. `/usr/local/bin` is used because tacklebox calls mksquashfs through `sudo -u … podman unshare`, and sudo's secure_path drops a PATH prepend. It then reads each `/LiveOS` superblock out of the ISO and fails the build on zstd. Retire the wrapper when tacklebox takes a compressor in the recipe. Regression test: `tests/regressions/test_issue_2705_*` (tunaOS#2705)
