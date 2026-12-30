---
symptom: "An installed `marlin` arm64 image stops in the initramfs: `Failed to start bootc setup root.`, then `Cannot open access to console, the root account is locked.` The arm64 boot probe reports `\"stage\": \"boot\", \"login\": false` for all six flavors (run 51493718372, [#5425](https://github.com/tuna-os/tunaOS/issues/5425))"
area: "boot"
legacy_row: 249
---

# An installed `marlin` arm64 image stops in the initramfs …

**Symptom:** An installed `marlin` arm64 image stops in the initramfs: `Failed to start bootc setup root.`, then `Cannot open access to console, the root account is locked.` The arm64 boot probe reports `"stage": "boot", "login": false` for all six flavors (run 51493718372, [#5425](https://github.com/tuna-os/tunaOS/issues/5425))

**Measured cause:** Read from the serial logs of xfce and cosmic; the other four were not read. `initramfs-setup` prints `Failed to mount composefs image`, `Opening ref 'images/<digest>'`, `Operation not supported (os error 95)`. The same boot prints `Btrfs loaded, zoned=yes, fsverity=no`: Arch Linux ARM's `linux-aarch64` 7.4.0-3 has `# CONFIG_FS_VERITY is not set`. The install log has `mkfs.ext4 ... -O verity`. The kernel of the install host has fs-verity, so bootc marked the files as verity files. A kernel without fs-verity returns `EOPNOTSUPP` from `open()` on such a file (`__fsverity_file_open` in `include/linux/fsverity.h`). `--allow-missing-verity` on ext4 does not help, because the open fails before the check that it relaxes.

**Fix:** On aarch64, `Containerfile.arch` changes the root filesystem in `50-marlin.toml` to xfs. bootc v1.16.10 does not require fs-verity on xfs (`supports_fsverity` in `install/config.rs`). amd64 keeps ext4. Rebuild the images before you run the probe again. Run 51595425357 booted gnome, kde, niri, xfce and tuna to a serial login prompt after this change. cosmic got past this failure too, but stopped after switch root in that run (row 263). Run 51691671265 booted it to a serial login prompt. Test: `tests/regressions/test_issue_5425_arm64_root_filesystem_without_fsverity.py`.
