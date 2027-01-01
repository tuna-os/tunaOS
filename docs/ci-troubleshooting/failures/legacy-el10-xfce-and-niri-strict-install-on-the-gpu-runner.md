---
symptom: "EL10 XFCE (and niri) strict install on the GPU runner: the live display freezes at 64 % on the bootloader step while the install itself finishes (yellowfin-xfce runs 44430413946, 44468617918, 44687727278). The compositor keeps page-flipping, but every frame is dropped; QEMU stderr shows `egl: eglMakeCurrent failed: EGL_BAD_ACCESS`, then `vrend_check_no_error: context error reported 2 \"xfwl4\"` and `Illegal command buffer`"
area: "installer"
---

# EL10 XFCE (and niri) strict install on the GPU runner: the live display freezes at 64 % …

**Symptom:** EL10 XFCE (and niri) strict install on the GPU runner: the live display freezes at 64 % on the bootloader step while the install itself finishes (yellowfin-xfce runs 44430413946, 44468617918, 44687727278). The compositor keeps page-flipping, but every frame is dropped; QEMU stderr shows `egl: eglMakeCurrent failed: EGL_BAD_ACCESS`, then `vrend_check_no_error: context error reported 2 "xfwl4"` and `Illegal command buffer`

**Measured cause:** Measured: virtio-gpu command processing ran on a vCPU thread. A synchronous `blk_pwrite` (pflash write while the guest updates EFI variables at the bootloader step) calls `aio_poll(qemu_aio_context)` there, which runs the virtio-gpu ctrl BH. virglrenderer then switches GL contexts off the main thread, `eglMakeCurrent` fails, and it marks the guest context `in_error` for good. QEMU ignores the failed submit, so fences still complete. Not the guest kernel, atomic KMS, the disk iothread, the VT, the capture path, or the QEMU/virglrenderer version (8.2/1.0 and 10.2/1.2 both fail). KWin and GNOME did not hit it in the runs seen; they are not proven immune

**Fix:** `scripts/build-gpu-qemu.sh` in iso-builder applies a patch that creates the virtio-gpu BHs in `iohandler_get_aio_context()` (main loop only) (iso-builder#648). With it: 0 `EGL_BAD_ACCESS`, 0 virgl context errors on both legs (yellowfin-xfce 44760338726). `SMITHAY_USE_LEGACY=1` in the live xfwl4 session (tunaOS#4779) did not fix this and only changed timing. Diagnose with QEMU's stderr, which `-daemonize` hides unless it is kept (tunaOS#4768)
