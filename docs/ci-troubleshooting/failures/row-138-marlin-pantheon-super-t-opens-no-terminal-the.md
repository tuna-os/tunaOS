---
symptom: "marlin:pantheon: Super+T opens no terminal. The installer e2e sends `meta_l-t` three times and reports \"no terminal prompt of the account within bound\" (iso-builder run 48433823821). gurnard opens io.elementary.terminal (run 44561280283)"
area: "installer"
legacy_row: 138
---

# marlin:pantheon: Super+T opens no terminal. The installer e2e sends `meta_l-t` three …

**Symptom:** marlin:pantheon: Super+T opens no terminal. The installer e2e sends `meta_l-t` three times and reports "no terminal prompt of the account within bound" (iso-builder run 48433823821). gurnard opens io.elementary.terminal (run 44561280283)

**Measured cause:** elementary binds Super+T with `[org.gnome.settings-daemon.plugins.media-keys:Pantheon] terminal=['<Super>t']`. Only Ubuntu's `gnome-settings-daemon` has that key (`ubuntu/media-keys-restore-terminal-keyboard-shortcut-schema.patch`). Arch's 51.1 does not (`gsettings get ... terminal`: `No such key "terminal"`), and Arch's pantheon-default-settings deletes the line. Arch also ships `io.elementary.settings-daemon.service` disabled (`systemctl --global is-enabled`: `disabled`)

**Fix:** `build_scripts/desktop/pantheon-terminal-shortcut.sh` sets `io.elementary.settings-daemon.applications application-shortcuts` to `[(1, 'io.elementary.terminal', @a{sv} {}, ['<Super>t'])]` and enables the daemon's user unit, when the media-keys schema has no `terminal` key. Icefish sets the same override. `verify-desktop-experience.sh pantheon` asserts the binding. Test: `tests/regressions/test_issue_5649_pantheon_super_t_opens_the_terminal.py`
