# Pantheon on Ubuntu (gurnard)

`gurnard:pantheon` is TunaOS on Ubuntu 24.04 (noble) with the Pantheon
desktop of elementary OS. It is experimental. This page lists what the image
needs, and why each part is there. Each part comes from a failed run.
The status date is 2026-11-29.

## What we can prove

- `gurnard:pantheon` passes all seven installer stages on USB and on CD in run
  46170085570, on the image of build 46164859591. A person read the stage 6
  pictures. They show a top bar with a clock and indicators, and a dock with
  five launchers.
- That run used a temporary branch with the `tuna-os/installer` pin of `fishermand`.
  Plain `main` does not pass yet, because the first-boot driver of tunaOS#5144
  is still open. In run 46192996083, stage 5 stayed unverified, and stages 6
  and 7 failed.
- Gala, the window manager, crashed on the disk page in some earlier runs. It
  stopped with SIGSEGV after a `clutter-timeline` check failed (run 46083846171).
  The crash happens when the session starts on a software renderer. It did not crash
  in the last four lanes, and the harness cannot avoid it.
  [What we can prove](WHAT-WE-CAN-PROVE.md) has the full table.

## Packages

`[desktops.pantheon.packages.apt]` in `tunaos.toml` is the list. The source
is `ppa:elementary-os/stable` for noble, plus `touchegg` from noble universe.

- **The shell.** The image first had `gala`, `wingpanel` and the greeter and
  nothing else. Its stage 6 picture showed a wallpaper and one `+` button
  (tunaOS#5149). Now `pantheon-shell` brings the dock, the notifications and
  `touchegg`. The list adds the eight wingpanel indicators, the quick settings,
  `elementary-artwork`, `io.elementary.settings` and the apps behind the dock
  launchers. The list leaves out `elementary-desktop`, because it recommends
  printers, `hplip`, `fwupd` and about 40 hunspell packages.
- **The bluetooth schema.** `wingpanel-indicator-bluetooth` needs the GSettings
  schema `io.elementary.desktop.bluetooth`. The package `io.elementary.bluetooth-daemon`
  ships it. Without that package, `wingpanel` aborts and restarts every second,
  and the top bar never appears (run 46154695400, tunaOS#5156).
- **No Flatpak stubs.** `appcenter`, `org.gnome.epiphany`, `io.elementary.music`
  and `io.elementary.videos` are stubs in the PPA. The epiphany stub adds the
  system Flatpak remote `appcenter`, and `verify-flatpak-remotes` stops the build.
  The Ubuntu package `epiphany-browser` conflicts with the PPA on
  `libgranite-7`. The dock launchers of those apps stay empty until a Flatpak install.
- **The first-run account.** `io.elementary.initial-setup` makes the first
  account. The installer makes none.
- **The screen reader.** `orca` is in the list. It also brings the AT-SPI
  typelib that the e2e harness needs to read the installer pages.

`tests/test_pantheon_shell_packages.py` pins the list.

## The session

The greeter package sets `user-session=pantheon-wayland` for LightDM. That
session ends at once in a VM with no GPU, so the login returned to the greeter
(run 46118111450). The Pantheon frontend installs a LightDM drop-in with
`user-session=pantheon` (tunaOS#5147). The live autologin already named the X11
session.

## The installer exception for GTK 4.14

The installer on this image is gnome-setup. Noble ships GTK 4.14, and upstream
gnome-setup needs GTK 4.20 for its translatable `<constant>` elements. So
`installer-medium/frontends/gnome-setup/compat/translatable-constant` carries
one patch, for the cells in its `cells` file only. The owner approved this
exception on 2026-11-27. The other cells that use it are `gurnard:tuna` and the Tuna cells of
`albacore`, `yellowfin`, `skipjack` and `flounder`.

- **Retire it when** the base of the cell ships GTK 4.20 or newer. Two checks
  keep that honest. One stops a build with a set on GTK 4.20. The other stops a
  build with no set on an older GTK.
- The patch is not upstream. The offer to upstream is a draft that nobody sent.

See [the gnome-setup README](../installer-medium/frontends/gnome-setup/README.md#compat-exceptions).

## What is not here

- Athens (`athens:pantheon`) is a separate BuildStream image on GNOME OS. It is
  local-only and has no installer run.
- Pantheon on Ubuntu Core Desktop is an investigation, not an image. See
  [UBUNTU-CORE-DESKTOP.md](UBUNTU-CORE-DESKTOP.md#pantheon-on-ubuntu-core-desktop).
