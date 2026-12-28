---
symptom: "gurnard-pantheon's live session shows \"Oh no! Something has gone wrong.\" (run 43501953347); the strict walkthrough never sees the installer"
area: "installer"
legacy_row: 79
---

# gurnard-pantheon's live session shows "Oh no! Something has gone wrong." (run …

**Symptom:** gurnard-pantheon's live session shows "Oh no! Something has gone wrong." (run 43501953347); the strict walkthrough never sees the installer

**Root cause:** The live-serial diagnostic (run 43540046366) shows `gnome-session-binary: Unable to find required component 'org.gnome.SettingsDaemon.*'` for 16 components, then `gnome-session-failed`; gala never starts. `pantheon-xsession-settings` depends on gnome-session-bin but nothing in `desktops.pantheon` installed `gnome-settings-daemon`, which ships those components, and apt runs with no recommends. The same journal logs no `org.a11y.Bus` provider.

**Fix:** Add `gnome-settings-daemon` and `at-spi2-core` to `desktops.pantheon.packages.apt.required`. Test: `tests/test_pantheon_session_has_its_settings_daemon.py`. The image and live overlay need a rebuild.
