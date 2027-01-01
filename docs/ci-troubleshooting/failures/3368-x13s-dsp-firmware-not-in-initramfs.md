---
symptom: "ThinkPad X13s has no sound or battery status; remoteproc offline"
area: hardware
---

# The X13s DSP driver is in the initramfs without its firmware

**Symptom.** ThinkPad X13s has no sound or battery status; remoteproc offline.
This is expected from the code and not yet seen on a laptop:
`/sys/class/remoteproc/*/state` says `offline`. The
inventory gate is green, because the driver is in the initramfs and the
firmware is in the image.

**Cause.** `qcom_q6v5_pas` was in `add_drivers`, so udev loads it in the
initramfs. It asks for the DSP firmware once, through
`request_firmware_nowait` in `rproc_trigger_auto_boot`, and does not ask again
after switch-root. The firmware was not in the initramfs: its names are in the
device tree (`firmware-name`), and the driver has no `MODULE_FIRMWARE` line that
dracut could read. dracut adds such files itself from 111 on
(`70devicetree-firmware`) and loads the driver early (`70qcom-adsp`,
[rhbz#2524935](https://bugzilla.redhat.com/show_bug.cgi?id=2524935)). Fedora 44
has dracut 108, and the module list of its arm64 build (run 52952616273, job
163945912820) has neither.

**Fix.** `[hardware.x13s.initramfs]` names the four files in `firmware` and the
driver in `early_drivers` (dracut's `force_drivers`). The build and
`scripts/verify-hardware-overlay.sh` fail if a file is not in the initramfs.
A driver in the initramfs is not enough: check its firmware there too.
