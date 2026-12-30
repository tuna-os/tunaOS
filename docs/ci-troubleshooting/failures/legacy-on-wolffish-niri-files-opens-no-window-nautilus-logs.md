---
symptom: "On wolffish:niri, Files opens no window: Nautilus logs `GLib-GIO-ERROR **: Settings schema 'org.freedesktop.Tracker3.Miner.Files' is not installed` and `Aborted (core dumped)`, while Ptyxis opens and wolffish:gnome's Files works (Bootables VM screenshots run 51708303070)"
area: "desktop"
---

# On wolffish:niri, Files opens no window: Nautilus logs …

**Symptom:** On wolffish:niri, Files opens no window: Nautilus logs `GLib-GIO-ERROR **: Settings schema 'org.freedesktop.Tracker3.Miner.Files' is not installed` and `Aborted (core dumped)`, while Ptyxis opens and wolffish:gnome's Files works (Bootables VM screenshots run 51708303070)

**Measured cause:** Wolfi's `nautilus` doesn't depend on `localsearch`, which ships that schema. The GNOME apk profile names `localsearch` and `tinysparql`; the Niri apk profile didn't

**Fix:** The Niri apk profile names both. Any Wolfi desktop that ships Nautilus needs them in its own list
