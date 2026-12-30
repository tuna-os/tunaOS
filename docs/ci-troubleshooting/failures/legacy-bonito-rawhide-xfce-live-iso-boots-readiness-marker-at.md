---
symptom: "`bonito-rawhide:xfce` live ISO boots (readiness marker at 15 s, `display manager matches xfce contract`) but every strict frame says `Display output is not active.` and the driver stops at `XFCE expected page not reached: Get started` (iso-builder run [43586178095](https://github.com/tuna-os/iso-builder/actions/runs/43586178095)); the serial log shows `Starting lightdm.service` next to `Started gdm.service`"
area: "installer"
---

# `bonito-rawhide:xfce` live ISO boots (readiness marker at 15 s …

**Symptom:** `bonito-rawhide:xfce` live ISO boots (readiness marker at 15 s, `display manager matches xfce contract`) but every strict frame says `Display output is not active.` and the driver stops at `XFCE expected page not reached: Get started` (iso-builder run [43586178095](https://github.com/tuna-os/iso-builder/actions/runs/43586178095)); the serial log shows `Starting lightdm.service` next to `Started gdm.service`

**Measured cause:** The Fedora XFCE profile installs `gdm` and links it into `graphical.target`. The `xfce-desktop` group's lightdm already owns `display-manager.service`, so `systemctl enable gdm` fails and both managers start. On Rawhide gdm 51 cannot start the X11-only XFCE session. It wins the race, and the autologin configured for LightDM goes nowhere.

**Fix:** `[desktops.xfce.packages.rawhide]` selects LightDM with an explicit X server and no gdm, as `xfce-arch` and `xfce-debian` do. Stable Fedora keeps its profile. `tests/test_xfce_rawhide_display_manager.py` pins both.
