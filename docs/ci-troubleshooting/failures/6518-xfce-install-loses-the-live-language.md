---
symptom: "installed system `LANG=C.UTF-8`"
area: "installer"
---

# 6518. XFCE installs on guppy and sailfin lose the live language

**Symptom.** image-installer warns on `guppy:xfce` and `sailfin:xfce`, USB and
CD ([run 52766345781](https://github.com/tuna-os/tunaOS/actions/runs/52766345781)):
the live session has `LANG=en_US.UTF-8`, the installed system `LANG=C.UTF-8`.

**Cause.** The pinned XFCE frontend sends a locale only after the person picks
one; tuna-os/installer#653 changed KDE, COSMIC and Niri, not XFCE. The installed
system then keeps the image's default, which was wrong in two different ways:

- **sailfin** had no `/etc/locale.conf`.
- **guppy** had `LANG=C.UTF-8` in `/etc/locale.conf`, with `/etc/env.d/02locale`
  linking to it. `env-update` had copied the value into `/etc/profile.env`
  (loaded by `/etc/profile`, which LightDM's Xsession sources, and by `pam_env`)
  and `/etc/environment.d/10-gentoo-env.conf`. Changing `locale.conf` alone
  leaves the session on `C.UTF-8`.

`Containerfile.arch` writes `en_US.UTF-8`, which is why marlin kept it.

**Fix.** `build_scripts/default-locale.sh` writes `LANG=en_US.UTF-8` to
`/etc/locale.conf` in the final stages of both Containerfiles and fails the build
if `locale -a` lacks it. On Gentoo it also removes the `02locale` link and `LANG`
from `profile.env`, `csh.env` and `10-gentoo-env.conf`, so that `locale.conf` is
the only source, and adds `/etc/profile.d/tunaos-locale.sh` to load it at login.

**Unproven.** No image-installer run on rebuilt images yet. Its warning reads
only `localectl status`, so a quiet warning does not prove the session's
language: check `echo $LANG` in the guppy XFCE session. Carry-over of any other
live language on XFCE is unproven: it needs the frontend to send the live
locale, then a bump of `installer-medium/frontends/xfce/pin.env`.
