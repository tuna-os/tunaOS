---
symptom: "gurnard-pantheon strict run 43384739294 (GPU runner): every frame says `Display output is not active.` ([#4547](https://github.com/tuna-os/tunaOS/issues/4547))"
area: "installer"
---

# gurnard-pantheon strict run 43384739294 (GPU runner): every frame says …

**Symptom:** gurnard-pantheon strict run 43384739294 (GPU runner): every frame says `Display output is not active.` ([#4547](https://github.com/tuna-os/tunaOS/issues/4547))

**Measured cause:** The live journal read over the UART (run 43443907569) shows `virtio_gpu` loaded and a render node present. The `pantheon-wayland` autologin session starts, logs `gnome-session-failed: Cannot open display`, and dies about every 3 seconds. lightdm restarts it, so nothing paints.

**Fix:** `desktop-pantheon.sh` chooses the X11 `pantheon` session for the live autologin and falls back to Wayland only when the image has no X11 session. Bats test `test_pantheon_live_session.bats`. The live overlay needs a rebuild.
