---
symptom: "installed system `LANG=C.UTF-8`"
area: "installer"
---

# 6518. XFCE installs on guppy and sailfin lose the live language

**Symptom.** image-installer warns on `guppy:xfce` and `sailfin:xfce`, USB and
CD ([run 52766345781](https://github.com/tuna-os/tunaOS/actions/runs/52766345781)):
the live session has `LANG=en_US.UTF-8`, the installed system `LANG=C.UTF-8`.

**Cause.** Two parts. The pinned XFCE frontend sends a locale only after the
person picks one; tuna-os/installer#653 changed KDE, COSMIC and Niri, not XFCE.
The installed system then keeps the image's default, and
`Containerfile.gentoo` and `Containerfile.opensuse` wrote none.
`Containerfile.arch` does, which is why marlin kept `en_US.UTF-8`.

**Fix.** `build_scripts/default-locale.sh` writes `LANG=en_US.UTF-8` in the
final stages of both files and fails the build if `locale -a` lacks it.

**Unproven.** No image-installer run on rebuilt images yet. Carry-over of any
other live language on XFCE is unproven: it needs the frontend to send the live
locale, then a bump of `installer-medium/frontends/xfce/pin.env`.
