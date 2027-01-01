---
symptom: "A cosmic, niri or `brussels:xfce` cell of the installer fails on a hosted runner. The guest has `[drm] features: -virgl`, `xfwl4` logs `failed to initialize gpu err=NoRenderNode`, niri logs `software EGL renderers are skipped` and draws a black screen, or niri freezes at the end of the install with `egl: eglMakeCurrent failed: EGL_BAD_ACCESS` in `e2e.log` (runs 46048824774, 45651256265, 46150465103)"
area: "installer"
legacy_row: 101
---

# A cosmic, niri or `brussels:xfce` cell of the installer fails on a hosted runner. The …

**Symptom:** A cosmic, niri or `brussels:xfce` cell of the installer fails on a hosted runner. The guest has `[drm] features: -virgl`, `xfwl4` logs `failed to initialize gpu err=NoRenderNode`, niri logs `software EGL renderers are skipped` and draws a black screen, or niri freezes at the end of the install with `egl: eglMakeCurrent failed: EGL_BAD_ACCESS` in `e2e.log` (runs 46048824774, 45651256265, 46150465103)

**Measured cause:** A hosted runner has no GPU. Without `libEGL.so.1`, `egl-headless` aborts. The render node of `vgem` has mode 0660, so the check for `--virgl` failed and dropped the flag. The suspected trigger is an EFI variable write to a block device: it runs in the vCPU thread, while the virtio-gpu code holds the EGL context. Nobody proved it. About half of the niri runs froze before the change

**Fix:** tunaOS#5113 installs the EGL libraries and opens the render node. tunaOS#5161 boots GPU cells from `OVMF.fd` with its variables in RAM: 4 of 4 lanes ran clean. [IMAGE-INSTALLER.md](../../IMAGE-INSTALLER.md#the-hosted-gpu-path) has the setup
