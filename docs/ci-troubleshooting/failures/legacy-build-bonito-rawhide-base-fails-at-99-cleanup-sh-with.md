---
symptom: "`Build Bonito-rawhide` `base` fails at `99-cleanup.sh` with `TUNAOS_WISHLIST_FAIL misses=5` (gstreamer1-plugins-good, -ugly, -libav, -bad-free, lame) on amd64 and arm64 ([#4499](https://github.com/tuna-os/tunaOS/issues/4499), run 42873889865)"
area: "build"
---

# `Build Bonito-rawhide` `base` fails at `99-cleanup.sh` with …

**Symptom:** `Build Bonito-rawhide` `base` fails at `99-cleanup.sh` with `TUNAOS_WISHLIST_FAIL misses=5` (gstreamer1-plugins-good, -ugly, -libav, -bad-free, lame) on amd64 and arm64 ([#4499](https://github.com/tuna-os/tunaOS/issues/4499), run 42873889865)

**Measured cause:** RPM Fusion stopped publishing `rpmfusion-*-release-rawhide.noarch.rpm` (`Status code: 403` from download1). The by-URL install ends in `\|\| true`, so RPM Fusion stayed absent. `gstreamer1-plugins-ugly` was then `No match for argument`, and a missing name aborts the strict and the `--skip-broken` transactions alike.

**Fix:** On Rawhide, `10-base-packages.sh` installs `rpmfusion-{free,nonfree}-release` from `free/fedora/development/rawhide/Everything/$basearch/os/` through a transient `--repofrompath` repo. That package ships `rpmfusion-*-rawhide.repo`. Only ffmpeg then drops (the allowlisted ffmpeg-libs skew).
