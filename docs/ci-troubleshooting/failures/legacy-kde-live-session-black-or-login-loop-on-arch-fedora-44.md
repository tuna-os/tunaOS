---
symptom: "KDE live session black or login loop on Arch, Fedora 44 and Tumbleweed images; the installed boot returns to the greeter after the password (marlin-kde, iso-builder run 43610665752: PAM succeeds, the session ends 11 s later; bonito-kde 43626578971: 40 black frames; sailfin-kde 43623501761: wallpaper only)"
area: "installer"
---

# KDE live session black or login loop on Arch, Fedora 44 and Tumbleweed images; the …

**Symptom:** KDE live session black or login loop on Arch, Fedora 44 and Tumbleweed images; the installed boot returns to the greeter after the password (marlin-kde, iso-builder run 43610665752: PAM succeeds, the session ends 11 s later; bonito-kde 43626578971: 40 black frames; sailfin-kde 43623501761: wallpaper only)

**Measured cause:** The images carry KWin 6.8, which dropped its QPainter renderer (kwin 35ed1ed0). `60-tunaos-software-gl` still exported `KWIN_COMPOSE=Q` and `LIBGL_ALWAYS_SOFTWARE=1`; kwin logs `Could not fulfill the requested compositing mode in KWIN_COMPOSE: 1 . Exiting.` and segfaults in `DrmGpu::assignOutputLayers`, ten restarts, then the session closes. EL10 and Ubuntu KWin (6.7 and older) still need the switches.

**Fix:** The generator exports neither switch when libkwin has no `QPainterBackend` class (present in Arch kwin 6.3.5 and 6.7.5, absent in 6.7.91 and 6.8.2); KWin 6.8 then selects its own llvmpipe render device. `tests/bats/test_software_gl_detection.bats` covers both. Needs an image rebuild and a live-overlay rebuild per cell.
