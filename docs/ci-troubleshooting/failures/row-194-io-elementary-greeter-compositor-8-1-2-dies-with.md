---
symptom: "`io.elementary.greeter-compositor` 8.1.2 dies with SIGSEGV in `greeter_compositor_window_manager_show_stage` just after `Using Wayland display name 'wayland-0'`; on mutter 50, meson stops first with `No supported mutter library found!` ([#5436](https://github.com/tuna-os/tunaOS/issues/5436))"
area: "desktop"
legacy_row: 194
---

# `io.elementary.greeter-compositor` 8.1.2 dies with SIGSEGV in …

**Symptom:** `io.elementary.greeter-compositor` 8.1.2 dies with SIGSEGV in `greeter_compositor_window_manager_show_stage` just after `Using Wayland display name 'wayland-0'`; on mutter 50, meson stops first with `No supported mutter library found!` ([#5436](https://github.com/tuna-os/tunaOS/issues/5436))

**Measured cause:** Reproduced with mutter 50.6 and `--headless --virtual-monitor 1280x800`: `Cogl.Color.from_string ("black")` returns NULL, because mutter 47 and later parse only hex colors. Release 8.1.2 also has no libmutter-18 support.

**Fix:** Apply upstream commits 8a82cb83 (hex colors) and 5678e1c8 (mutter 50), as `gentoo-overlay/pantheon-base/greeter/files/` does. A build that passes does not show this crash: start the compositor headless too.
