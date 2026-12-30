---
symptom: "An installed `bonito:xfce` stays on the greeter after the login (run 46196856045). The journal shows `Starting gdm.service` and `Starting lightdm.service` at 6.5 s, then `lightdm.service: Main process exited, code=exited, status=1/FAILURE`"
area: "desktop"
legacy_row: 93
---

# An installed `bonito:xfce` stays on the greeter after the login (run 46196856045). The …

**Symptom:** An installed `bonito:xfce` stays on the greeter after the login (run 46196856045). The journal shows `Starting gdm.service` and `Starting lightdm.service` at 6.5 s, then `lightdm.service: Main process exited, code=exited, status=1/FAILURE`

**Measured cause:** Fedora's `85-display-manager.preset` enables every installed display manager. GDM is a dependency of the XFCE image, so `graphical.target.wants/gdm.service` sat next to LightDM. Both start on VT 1 and LightDM exits when the login starts

**Fix:** tunaOS#5169: the XFCE branch of `40-services.sh` disables `gdm.service` and installs the preset `10-tunaos-xfce-dm.preset`, which sorts first. `tests/test_xfce_display_manager_services.py` pins it. The rebuilt image passes all seven stages (run 46215623415)
