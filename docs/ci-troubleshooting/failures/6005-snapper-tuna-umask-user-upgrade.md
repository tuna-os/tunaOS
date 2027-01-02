---
symptom: "Gtk-WARNING: Failed to open display, store-app-exit=1, WAYLAND_DISPLAY=unset (Snapper Tuna, gdm-greeter on boot N/rollback)"
area: "desktop"
---

# Snapper Tuna: `tuna-compositor` exits on boot 2+ when `umask 0002` makes `$XDG_CACHE_HOME/tuna` group-writable

**Symptom:** Gtk-WARNING: Failed to open display, store-app-exit=1, WAYLAND_DISPLAY=unset (Snapper Tuna, gdm-greeter on boot N/rollback) during `lifecycle` (`gnome-calculator` from the store, `build-snapper.yml` run `52037877528` and run `52447906977` after waiting 120 seconds, [#6005](https://github.com/tuna-os/tunaOS/issues/6005)). On the other six desktops in run `52037877528`, the app exited with `124` (stayed open for 45 seconds).

**Measured cause:**
1. On boot 1 (`snapper-tuna-evidence/serial.log` and `last-report.txt` in run `52037877528`), `tuna-compositor` and `tuna-shell-gtk` started and drew the desktop (`session.png`), and `gdm-greeter` never ran.
2. On `boot N` (`serial-n.log`) and `rollback` (`serial-rollback.log`), `gdm-greeter` (`session-c3.scope`) ran — only on `tuna`, on none of the other six desktops. `store-app.log` found zero sockets (not even `tuna-wayland-0.control`) in `/run/user/1000/snap.tuna-desktop-session/` with `.snapper-wayland.*` left behind, and run `52447906977` confirmed the socket still did not appear after waiting 120 seconds (app exited in 461 ms at `191.6 s`).
3. Ubuntu's default `umask` for user `gate` is `0002` (evidenced by `srwxrwxr-x` on session Wayland sockets in `store-app.log` of the other Snapper desktops). On boot 1, `tuna-compositor` (`wallpaper.rs` and `monitors.rs` via `std::fs::create_dir_all` in upstream `tuna-os/tuna-desktop` `v1.0.0-beta.3`) created `$XDG_CACHE_HOME/tuna` (`$SNAP_USER_COMMON/.cache/tuna`) with mode `0775` (`g+w`).
4. On boot 2+ (`boot N`, `boot N+1`, `rollback`), `tuna-compositor` runs `user_upgrade::prepare()` before binding `tuna-wayland-0.control` or `wayland-0`. Its `owned_directory()` check requires `(stat.st_mode & 0o022) == 0` on `$XDG_CONFIG_HOME/tuna`, `$XDG_CACHE_HOME/tuna`, `$XDG_DATA_HOME/tuna`, `$XDG_DATA_HOME/tuna-shell`, and `$XDG_STATE_HOME/tuna-shell`; seeing `0775`, it aborts before creating any socket and GDM falls back to `gdm-greeter`.

**Fix:**
- `snapper/snaps/tuna-desktop-session/scripts/run-session.sh` sets `umask 022` before creating `$XDG_*_HOME` or launching `tuna-session`, and strips `go-w` from existing non-symlink `$XDG_*_HOME` and `tuna`/`tuna-shell` directories.
- `store_app_report` in `snapper/ci.sh` waits up to 120 seconds for a `wayland-[0-9]` socket before running the store app (and prints the session journal when no socket appears), retries `snap install` up to three times (warning on store/SSH failure), and stops the VM and fails the build when an installed app exits non-124.
- Regression tests in `tests/regressions/test_issue_6005_snapper_store_apps_reach_the_session.py` (`test_tuna_session_keeps_xdg_directories_private_across_reboots` plus the `store_app_report` gate, wait, and retry tests). Confirmed in `build-snapper.yml` run `52483307735`: `gate (tuna)` passed (`store-install-exit=0`, `wayland-0 after 0s`, `store-app-exit=124`, `store app: gnome-calculator stayed open for 45 seconds`), along with `gnome`, `xfce`, `cosmic`, `niri`, and `pantheon` (`store-app-exit=124`); `gate (kde)` (proven `store-app-exit=124` in run `52037877528`) failed in `build_upstream` (`upstream snap plasma-desktop-session: try 3 failed` on `apt update`) before VM boot.
