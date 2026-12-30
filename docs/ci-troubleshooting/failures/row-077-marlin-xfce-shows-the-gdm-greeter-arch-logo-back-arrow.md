---
symptom: "marlin-xfce shows the GDM greeter (Arch logo, back arrow, no user) on every frame and never autologins; serial reports `display manager: gdm.service` (iso-builder run 43504493064, after row 76's fix)"
area: "installer"
legacy_row: 77
---

# marlin-xfce shows the GDM greeter (Arch logo, back arrow, no user) on every frame and …

**Symptom:** marlin-xfce shows the GDM greeter (Arch logo, back arrow, no user) on every frame and never autologins; serial reports `display manager: gdm.service` (iso-builder run 43504493064, after row 76's fix)

**Root cause:** GDM 50 no longer starts X11 sessions, and Arch ships XFCE as an X11 session only. Row 76's script left GDM with a single X11 entry it cannot launch, and `AutomaticLogin=liveuser` from the live adapter found nothing to start. Measured: the greeter and the `gdm.service` name. [INFERENCE] the GDM 50 X11 removal as the reason; no GDM journal was captured

**Fix:** `xfce-arch` uses LightDM: `lightdm`, `lightdm-gtk-greeter` and `accountsservice` replace `gdm` in the package list, and `display_manager = "lightdm"`. The live adapter's X11 branch already writes LightDM autologin and enables the unit it finds. Without gdm the image carries no GNOME sessions, so `xfce-arch` stops running `xfce-gdm-session`. The script and its operation entry are deleted in a second change: the package-source check reads the base `tunaos.toml` with the new operation list and fails while the base still names it. After the merge, rebuild `marlin:xfce` and its live overlay, then dispatch `marlin-xfce` on `main`
