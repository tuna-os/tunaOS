---
symptom: "`hummingbird:cosmic` fails in `install-desktop.sh cosmic` with `nothing provides libvorbis.so.0 ... needed by libsndfile`, `cosmic-files requires gvfs` and `nothing provides libreport-filesystem needed by mdadm` (job 140875516538). After utah is added, the error is `cosmic-comp ... requires libdisplay-info.so.3`"
area: "desktop"
legacy_row: 112
---

# `hummingbird:cosmic` fails in `install-desktop.sh cosmic` with …

**Symptom:** `hummingbird:cosmic` fails in `install-desktop.sh cosmic` with `nothing provides libvorbis.so.0 ... needed by libsndfile`, `cosmic-files requires gvfs` and `nothing provides libreport-filesystem needed by mdadm` (job 140875516538). After utah is added, the error is `cosmic-comp ... requires libdisplay-info.so.3`

**Measured cause:** `tunaos-hummingbird` has no `libvorbis`, `libreport-filesystem` or `fprintd`. At priority 4, utah's `libdisplay-info` 0.4 replaces the 0.3 that `cosmic-comp` needs

**Fix:** The `cosmic-hummingbird` stage mounts utah, and cosmic's hummingbird section reads it at priority 6, below `tunaos-hummingbird`. To measure, run `dnf install --assumeno` in the pinned base with both repositories. The cosmic contract then stopped at `missing required path: ... libgstlibav.so` (run 46737968341): the `tunaos-hummingbird` ffmpeg builds need `GLIBC_2.44`, so a before-install operation takes `ffmpeg-free` and `gstreamer1-plugin-libav` from utah. Next, `ffmpeg` did not start (`libjxl.so.0.11: cannot open shared object file`): the `glycin-loaders` package in `tunaos-hummingbird` provides that soname for a private copy, so the operation names `libjxl`. Then `verify-desktop-wallpaper.sh` stopped on `greetd runs 'agreety --cmd /bin/sh'` (run 46789827684): the section sets `display_manager = "cosmic-greeter"`, as EL10 and Arch do
