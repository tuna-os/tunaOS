# XFCE experience

This is the contributor-owned home for TunaOS XFCE defaults: panel/session
behavior, greeter styling, and portable user defaults. Keep defaults in
`files/` portable across supported distributions. Do not add packages or
external repositories here.

## Screen reader

Orca's own autostart entry lists `OnlyShowIn=GNOME;MATE;Unity;Cinnamon;`, and
xfce4-session does not read `AutostartCondition`. So no XFCE session starts
Orca from the GSettings key
`org.gnome.desktop.a11y.applications screen-reader-enabled`.
`files/etc/xdg/autostart/tunaos-xfce-screen-reader.desktop` runs
`/usr/libexec/tunaos/xfce-screen-reader`, which starts `orca --replace` when
the key is on.

The installer's first-login script (fishermand, ConfigureTarget
`accessibility`) sets that key. The wrapper waits up to 15 s for that script.
Orca itself comes from the desktop's package list (tunaOS#5015).
`tests/test_xfce_screen_reader.py` runs the wrapper with stand-ins.

## Wayland session on the user bus

`startxfce4 --wayland` in xfce4-session 4.21 always starts the compositor
through `dbus-run-session`. The desktop then gets a private D-Bus, and on EL10
SELinux stops the start of the accessibility bus on that bus (tunaOS#5281). So
when xfwl4 is the compositor, `build_scripts/desktop/xfce-greeter.sh` sets the
XFCE `wayland-sessions` entry to
`/usr/libexec/tunaos/xfce-wayland-session xfwl4`. The launcher,
`build_scripts/desktop/xfce-wayland-session`, which `xfce-greeter.sh` installs
because most build contexts carry only `experiences/tuna`, runs the XFCE xinitrc on `$XDG_RUNTIME_DIR/bus`.
If no user bus exists, it starts `startxfce4 --wayland` instead.
`verify-desktop-experience.sh` fails the build when the greetd session list
still starts XFCE with `startxfce4 --wayland`.
