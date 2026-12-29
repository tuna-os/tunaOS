---
symptom: "Gtk-WARNING: Failed to open display, store-app-exit=1, WAYLAND_DISPLAY=unset (Snapper Tuna, gnome-calculator from the store)"
area: "desktop"
---

# Snapper Tuna: a store app started before the compositor had made its socket

**Symptom:** Gtk-WARNING: Failed to open display, store-app-exit=1, WAYLAND_DISPLAY=unset (Snapper Tuna, gnome-calculator from the store). `build-snapper.yml` run 52037877528, `snapper-tuna-evidence/store-app.log` ([#6005](https://github.com/tuna-os/tunaOS/issues/6005)). On the other six desktops the same app exited with 124 (still open after 45 seconds).

**Measured cause:** In that `store-app.log` the runtime directory held `wayland-0 -> snap.tuna-desktop-session/wayland-0` and the `.snapper-wayland.*` marker of `snapper-link-wayland`, and no socket. The journal lines of that run are stamped 68 seconds after boot (`[   68.8…]`); the other desktops had their socket by 37 to 50 seconds. `snap connections` showed `wayland  gnome-calculator:wayland  tuna-desktop-session:wayland`, so snapd's connection was right. The artifact has no journal of the Tuna session for that boot. That the app ran before the compositor made its socket is the cause the evidence supports, not a proven one.

**Fix:** `store_app_report` in `snapper/ci.sh` waits up to 120 seconds for a `wayland-<n>` socket before it starts the app, then lists the sockets and prints how long it waited (`--- sockets, wayland-1 after 16s`, or `--- sockets, no socket after 120s`). A later failure with `no socket after 120s` means the compositor never made one; a failure with a socket means another cause. The report fails the build only for an app that was installed and did not stay open. A failed `snap install` (retried three times) is a warning. Tests: `tests/regressions/test_issue_6005_snapper_store_apps_reach_the_session.py` runs the remote script with a socket that appears late (`test_the_app_starts_after_the_session_made_its_socket`, `test_a_session_without_a_socket_is_reported_after_the_full_wait`) and with a store that fails (`test_a_store_that_never_installs_the_app_is_a_warning`). No run has shown Tuna open with the wait yet.
