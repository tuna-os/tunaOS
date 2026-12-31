---
symptom: "marlin-xfce boots a live GNOME session: frames show \"Marlin Installer\" under a GNOME top bar, and the XFCE driver stops after the welcome page (iso-builder run 43429585359)"
area: "installer"
legacy_row: 76
---

# marlin-xfce boots a live GNOME session: frames show "Marlin Installer" under a GNOME top …

**Symptom:** marlin-xfce boots a live GNOME session: frames show "Marlin Installer" under a GNOME top bar, and the XFCE driver stops after the welcome page (iso-builder run 43429585359)

**Root cause:** Measured: the serial log names `gdm.service` as the display manager, and Arch's `gdm` package depends on `gnome-shell` and `gnome-session`, so the image carries GNOME's session entries and GDM's fallback prefers GNOME over XFCE. [INFERENCE] the installed system would do the same at its greeter

**Fix:** `xfce-gdm-session.sh` deletes every non-XFCE entry from `/usr/share/{xsessions,wayland-sessions}` and fails when no XFCE entry exists. `xorg-server` joins the Arch XFCE package list because the remaining XFCE session is X11 and `xfce4-session` does not depend on it
