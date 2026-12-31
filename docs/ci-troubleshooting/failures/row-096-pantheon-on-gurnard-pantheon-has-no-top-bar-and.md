---
symptom: "Pantheon on `gurnard:pantheon` has no top bar, and `wingpanel` restarts every second (run 46154695400). The journal has `GLib-GIO-ERROR: Settings schema 'io.elementary.desktop.bluetooth' is not installed` and SIGTRAP"
area: "desktop"
legacy_row: 96
---

# Pantheon on `gurnard:pantheon` has no top bar, and `wingpanel` restarts every second (run …

**Symptom:** Pantheon on `gurnard:pantheon` has no top bar, and `wingpanel` restarts every second (run 46154695400). The journal has `GLib-GIO-ERROR: Settings schema 'io.elementary.desktop.bluetooth' is not installed` and SIGTRAP

**Measured cause:** `wingpanel-indicator-bluetooth` needs the GSettings schema `io.elementary.desktop.bluetooth`. The package `io.elementary.bluetooth-daemon` ships it, and nothing depended on that package. A headless run in `ubuntu:24.04` showed an abort with the indicator alone and no abort with the daemon too

**Fix:** tunaOS#5156 adds `io.elementary.bluetooth-daemon` to the list. Do not install `appcenter`, `org.gnome.epiphany`, `io.elementary.music` or `io.elementary.videos` from the PPA: they are Flatpak stubs that add the `appcenter` remote, and `verify-flatpak-remotes` stops the build (build 46146029995). The dock launchers of those apps stay empty until a Flatpak install. Run 46170085570 passes all seven stages
