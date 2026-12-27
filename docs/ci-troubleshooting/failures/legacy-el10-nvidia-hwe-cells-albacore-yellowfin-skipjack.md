---
symptom: "EL10 `*-nvidia-hwe` cells (`albacore`, `yellowfin`, `skipjack` `gnome-nvidia-hwe`) drop to the emergency shell with `mount: /sysroot: unknown filesystem type 'xfs'` ([#2518](https://github.com/tuna-os/tunaOS/issues/2518))"
area: "nvidia"
---

# EL10 `*-nvidia-hwe` cells (`albacore`, `yellowfin`, `skipjack` `gnome-nvidia-hwe`) drop …

**Symptom:** EL10 `*-nvidia-hwe` cells (`albacore`, `yellowfin`, `skipjack` `gnome-nvidia-hwe`) drop to the emergency shell with `mount: /sysroot: unknown filesystem type 'xfs'` ([#2518](https://github.com/tuna-os/tunaOS/issues/2518))

**Measured cause:** **Not a dracut omission.** Measured 2026-11-06 in `ghcr.io/tuna-os/skipjack:gnome` (dracut-107-11.el10) with the akmods `coreos-stable` kernels fc43 `7.2.11-100` and fc44 `7.2.11-200` and this repo's dracut config: the initramfs carries `kernel/fs/xfs/xfs.ko.xz` for both (modules are `.ko.xz` on Fedora and EL10 alike). Direct-kernel boot of that initramfs reproduced the exact error; from the emergency shell `modprobe xfs` loaded the module and `mount -t xfs /dev/vda /sysroot` worked. The kernel cannot ask for the module: mounting a filesystem that is not built in makes it exec `CONFIG_MODPROBE_PATH`, and Fedora kernels set `/usr/bin/modprobe` (Fedora merged `/usr/sbin` into `/usr/bin`) while EL10 only has `/usr/sbin/modprobe` (EL10's own kernel says `/usr/sbin/modprobe`). `/proc/sys/kernel/modprobe` read `/usr/bin/modprobe`, which did not exist, so every kernel-initiated module load failed. Fedora's config builds ext4 and btrfs in and leaves xfs modular, so only an xfs root shows it.

**Fix:** `20-nvidia.sh` reads `CONFIG_MODPROBE_PATH` from the kernel's `config` file under `/usr/lib/modules`, symlinks it to the real `modprobe` when it does not exist, and passes `--install` for it to dracut; it does nothing on a kernel whose path resolves (EL10's, so every non-HWE cell). `verify-nvidia.sh` fails the build when the path is missing from the image or the initramfs. Re-measured in the same container: the rebuilt initramfs booted past `sysroot.mount` (`XFS (vda): Ending clean mount`); that boot had an empty root, so it stops at switch-root and is **not** a full image boot. The cells stay `build_image: false` until a Gate boots one. Do not add `--filesystems` (breaks non-HWE cells, #2517).
