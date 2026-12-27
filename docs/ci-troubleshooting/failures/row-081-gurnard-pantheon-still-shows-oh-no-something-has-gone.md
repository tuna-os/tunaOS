---
symptom: "gurnard-pantheon still shows \"Oh no! Something has gone wrong.\" after row 79's fix: panel and dock paint, then the error screen appears about 90 s into the session (run 43558956094)"
area: "desktop"
legacy_row: 81
---

# gurnard-pantheon still shows "Oh no! Something has gone wrong." after row 79's fix: panel …

**Symptom:** gurnard-pantheon still shows "Oh no! Something has gone wrong." after row 79's fix: panel and dock paint, then the error screen appears about 90 s into the session (run 43558956094)

**Root cause:** Measured in the live journal: `gnome-session-binary: Unit gnome-session-x11@pantheon.target not found`, fallback to non-systemd startup, `Application 'gala.desktop' failed to register before timeout`, `Unrecoverable failure in required component gala.desktop`. Gala was running; it just never registered through the legacy path. A noble container with `--no-install-recommends gala pantheon-xsession-settings` has gnome-session-bin but no `gnome-session-*` units in `/usr/lib/systemd/user`: `gnome-session-common` is only a Recommends.

**Fix:** Add `gnome-session-common` to `desktops.pantheon.packages.apt.required`. Test: `tests/test_pantheon_session_has_its_settings_daemon.py`. The image and live overlay must be rebuilt.
