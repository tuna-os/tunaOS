---
symptom: "`albacore:gnome` strict guest test: live screen stays black, `GUI did not transition from unknown to welcome` on both legs; serial log shows `gnome-shell[…]: segfault at 8 … in libgallium-25.2.7.so[35d6f…]` three times after `Started gdm.service` (iso-builder run 43435702658; same crash as [#3969](https://github.com/tuna-os/tunaOS/issues/3969))"
area: "installer"
---

# `albacore:gnome` strict guest test: live screen stays black …

**Symptom:** `albacore:gnome` strict guest test: live screen stays black, `GUI did not transition from unknown to welcome` on both legs; serial log shows `gnome-shell[…]: segfault at 8 … in libgallium-25.2.7.so[35d6f…]` three times after `Started gdm.service` (iso-builder run 43435702658; same crash as [#3969](https://github.com/tuna-os/tunaOS/issues/3969))

**Measured cause:** `60-tunaos-software-gl` forced `LIBGL_ALWAYS_SOFTWARE=1` on every session of a VM without 3D. With it, mutter finds GBM not hardware accelerated, probes an EGLDevice for EGLStream, and the explicit-software device path in Alma's `mesa-25.2.7-4.el10.alma.5` dereferences NULL. Upstream fixed it in Mesa 26.0.2 (`c9b29866`). yellowfin and skipjack GNOME pass the same strict test, so this is the Mesa build, not the harness. Their Mesa version is not measured here [INFERENCE: newer].

**Fix:** The generator prints no `LIBGL_ALWAYS_SOFTWARE` when `/usr/bin/gnome-shell` exists and the installed `libgallium-X.Y.Z.so` is older than 26.0.2; mutter falls back to llvmpipe itself. `tests/bats/test_software_gl_detection.bats` holds it. Rebuild `albacore:gnome` and its live overlay before re-running the cell.
