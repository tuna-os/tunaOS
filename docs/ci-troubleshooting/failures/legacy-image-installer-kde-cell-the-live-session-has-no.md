---
symptom: "Image installer, KDE cell: the live session has no installer window and no readiness stamp; the user journal has `app-org.tunaos.installer-live@autostart.service: Main process exited, status=134` 3.5 s after start (run 45610703034)"
area: "installer"
---

# Image installer, KDE cell: the live session has no installer window and no readiness …

**Symptom:** Image installer, KDE cell: the live session has no installer window and no readiness stamp; the user journal has `app-org.tunaos.installer-live@autostart.service: Main process exited, status=134` 3.5 s after start (run 45610703034)

**Measured cause:** `flatpak install --no-related` left out `org.freedesktop.Platform.GL.default`: the Qt Quick frontend has no GL and aborts before its first frame. `flatpak list` shows the app and the runtime only

**Fix:** Install the GL extension of the runtime, pinned by commit (`GL_REF`, `GL_COMMIT_*` in `frontends/*/pin.env`)
