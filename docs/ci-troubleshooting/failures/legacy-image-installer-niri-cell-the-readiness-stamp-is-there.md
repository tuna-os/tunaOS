---
symptom: "Image installer, niri cell: the readiness stamp is there and every screenshot is black; the journal has `niri::backend::tty: ... software EGL renderers are skipped` (runs 45637943733, 45651256265)"
area: "installer"
---

# Image installer, niri cell: the readiness stamp is there and every screenshot is black …

**Symptom:** Image installer, niri cell: the readiness stamp is there and every screenshot is black; the journal has `niri::backend::tty: ... software EGL renderers are skipped` (runs 45637943733, 45651256265)

**Measured cause:** niri 26.04 needs a hardware renderer. Plain virtio-vga and virgl over the vgem node of a hosted runner both give a software one

**Fix:** Run the cell on a host with a GPU; the harness fails a one-color screen
