# Live-session frontends

Each desktop cell shows one installer in its live session. This directory
holds the dispatcher and the per-desktop installers. The medium runs them
at build time, inside the payload stage of `Containerfile.live`.

## Dispatcher

```bash
installer-medium/frontends/install-frontend.sh DESKTOP ROOT [--dry-run]
installer-medium/frontends/build-frontend.sh DESKTOP OUTDIR [--dry-run]
```

`DESKTOP` is `gnome`, `tuna`, `kde`, `cosmic`, `niri`, `xfce` or `pantheon`.
An unknown name fails; there is no default. `build-live-image.sh` takes the
name from `[installer_medium.frontends]` in `tunaos.toml`, which maps the
desktop of a flavor to one of these directories. A hardware flavor such as
`kde-nvidia` uses the directory of its desktop. A `base` flavor has no
graphical session and gets no medium.

`ROOT` is a scratch tree, never `/`.
`Containerfile.live` copies it over the live image. `build-frontend.sh` runs
`DESKTOP/build.sh OUTDIR` when that file exists. `install-frontend.sh` then
installs the shared launcher and runs `DESKTOP/install.sh ROOT`.

## Contract for `DESKTOP/install.sh`

The dispatcher sets `MEDIUM_FRONTENDS` (this directory) and, when `build.sh`
ran, `MEDIUM_PAYLOAD` (its output). The script gets `ROOT` as `$1`. It
sources `lib.sh` and must:

1. Call `fe_init "$1" DESKTOP`.
2. Install the frontend below `ROOT` with `fe_install`, `fe_write` or
   `fe_install_tree`. Each call records its paths for the post-install hook.
3. Write one autostart entry with `fe_autostart`. The entry runs
   `/usr/libexec/medium-live-installer`. The launcher does nothing without
   `tunaos.live` on the kernel command line and sets
   `TUNA_INSTALLER_BACKEND=daemon`. Never write `OnlyShowIn=`.
4. Declare the readiness stamp with `fe_stamp native` or `fe_stamp launcher`.
5. Put anything that only a live boot may change (autologin, for example) in
   a hook with `fe_live_setup_hook`. `medium-live-setup` runs it as root.

The dispatcher checks the autostart entry, the payload list and the stamp
declaration, and fails the build when one is missing. Only coreutils, bash
and `install` are safe to call in `install.sh`; build tools belong in
`build.sh`. Write nothing outside `ROOT`.

### Readiness stamp

The frontend writes `$XDG_RUNTIME_DIR/tuna-installer-ready` itself
(`native`), as `docs/INSTALLER-FRONTENDS.md` section 1 describes. When it
cannot, `fe_stamp launcher` makes the launcher write it once the frontend owns
a session bus name. That proves the process started, not that a frame reached
the screen, so the launcher entries use the signal `bus-name`. The smoke test
of the old ISO rejects that value; the medium end-to-end harness reads only `app_id`.

## Desktops in this directory

| Desktop | Frontend | Owner |
|---|---|---|
| `gnome`, `pantheon`, `kde`, `cosmic`, `niri`, `xfce` | our installer on Rune for that desktop (tuna-os/installer `DESKTOP-rune/`), built from the one commit in `rune/PIN` | this directory |
| `tuna` | gnome-setup from `gnome-setup/` (pinned upstream plus patch series): Tuna Desktop runs gnome-shell behind GDM | this directory |

The GNOME media of Snapper and Icefish take gnome-setup too, through
`MEDIUM_GNOME_FRONTEND=gnome-setup`.

### Our installer on Rune

It is a program of the medium at `/usr/bin/bootc-installer-DESKTOP`, not a
Flatpak: it reads the firmware's Secure Boot variable. It writes the readiness
stamp itself. The parts all six desktops use are in `rune/`:

- `PIN`: the commit of tuna-os/installer. All desktops move together. To move
  them, change `INSTALLER_PIN`.
- `build.sh DESKTOP OUTDIR`: builds the program with a pinned Rust. It then runs
  `check-glibc`, which fails when the program needs a newer glibc than the
  oldest cell has (2.39, on EL10 and Ubuntu 24.04). The payload stage is newer
  than that.
- `install-rune.sh`: installs the program, its icon, its desktop entry and the
  launcher `/usr/libexec/medium-live-rune`, which gives it the live language.

`DESKTOP/install.sh` adds only what the session of that desktop needs.

GNOME and Pantheon images have a first-boot setup that makes the account. KDE,
COSMIC, Niri and XFCE have none, so there the installer must ask for it.
`live-account-step.sh` (run by `Containerfile.live`) adds the `user` step to the
recipe of those four media.

`gnome/pages.conf` puts the live flow in gnome-setup: language, keyboard,
try or install, installer, disk passphrase, recovery key, done. The finish
step is `medium-install-post@.service`.

GNOME Shell reads some settings before the autostart entry runs. The boot hook
`40-gnome-live-settings` (`gnome/live-settings`) compiles
`gnome/live-settings.keyfile` into the live user's dconf database before the
display manager starts. The keyfile turns off the Welcome dialog, the idle
blank and sleep. The hook then reads each value back with `gsettings` and fails
when the session would not see it. For a live-only setting, do not use a
gschema override or a dconf system database. The installer copies the medium,
so the installed system gets them too (#5260).

## The live session of `cosmic`, `niri`, `xfce` and `kde`

When `DESKTOP/live-setup` exists, `fe_install_session_hook` installs it as the
boot hook `/usr/lib/medium-live/live-setup.d/50-DESKTOP-session`, and
`live-greeter.sh` as `/usr/lib/medium-live/greeter.sh`.

The build writes no greeter config and no compositor config. The payload
stage is a scratch tree on a Fedora builder; the files of the cell are not
there. The boot hook writes them on a `tunaos.live` boot, when the root is a
RAM overlay. An installed system never runs the hook.

### Greeter autologin

The hook does not assume a display manager. It reads the unit that
`display-manager.service` points to. Without that alias it looks in `graphical.target.wants`. It continues
only when it finds one display manager there. Any other case stops
`medium-live-setup` with an error: there is no default.

| Desktop | Display manager the hook accepts | What the hook writes |
|---|---|---|
| `cosmic` | `greetd.service` or `cosmic-greeter.service` | the greetd config that the unit names in `ExecStart` (`--config`), else `/etc/greetd/config.toml`; the session command is `cosmic-session` |
| `niri` | `greetd.service` or `cosmic-greeter.service` | the same file; the session command is `niri-session`. It also adds the installer line to the niri config |
| `xfce` | `lightdm.service` | `/etc/lightdm/lightdm.conf.d/90-medium-live-autologin.conf` with the X11 session `xfce` or `xfce4` |
| `xfce` | `greetd.service` | the greetd config; the command is `/usr/lib/medium-live/xfce-wayland-session COMPOSITOR` for the first of `xfwl4`, `labwc`, `wayfire`. The launcher runs the XFCE xinitrc on the user bus. A private bus from `dbus-run-session` cannot start `org.a11y.Bus` under SELinux on EL10 (tunaOS#5269) |
| `kde` | no hook | `medium-live-setup` writes `/etc/sddm.conf.d/medium-live.conf` |

The hook replaces the whole greetd file. The image's file can already hold a
`[general]` table. A second table of that name is not valid TOML. The new file sets
`source_profile = false`, an `initial_session` and a `default_session` for
the live user. The session command runs through `systemd-cat -t
medium-live-session`, so `journalctl -t medium-live-session` shows why a
session stopped.

greetd skips `initial_session` after a restart in the same boot, and gives
`default_session` the logind class `greeter`. A `greeter` session loses to any
other login of the live user, and polkit then denies the installer. The hook
adds `pam_env` to `greetd-greeter`, so that session is of class `user` too
(tunaOS#5352).

### Autostart in the session

COSMIC and XFCE run `/etc/xdg/autostart`. niri has two start paths:
`niri.service` wants `xdg-desktop-autostart.target`, and the hook adds a
`spawn-at-startup` line to the live user's `~/.config/niri/config.kdl`. When
that file is absent, the hook first copies the image default there, because
niri reads only one file. The hook does not write below `/usr`. Both paths run the
launcher with `--once`. The second launcher finds the lock in
`$XDG_RUNTIME_DIR` and starts nothing.

### Evidence of 2026-11-25

`podman run` on the published images of that date gave:

| Image | Display manager | Config | Sessions |
|---|---|---|---|
| `bonito:cosmic` `6793503c795a` | `cosmic-greeter.service` (`greetd.service` is disabled) | `/etc/greetd/cosmic-greeter.toml` | `wayland-sessions/cosmic.desktop` |
| `bonito:niri` `a2dcc3b1d7e3` | `greetd.service`, greeter `dms-greeter` | `/etc/greetd/config.toml` | `wayland-sessions/niri.desktop`; `/usr/share/niri/config.kdl` only |
| `bonito:xfce` `c94c945d8b4c` | `lightdm.service`; `gdm.service` is also in `graphical.target.wants` | `/etc/lightdm` | `xsessions/xfce.desktop`; no Wayland compositor |

Each hook ran inside its image (`podman run`, after `useradd liveuser`) and
wrote the file above. No medium has booted with these hooks. No person measured the other bases
(EL10, Arch, Debian, Ubuntu, openSUSE, Gentoo). There the hook fails when it
does not know the display manager. On `bonito:xfce` two display managers start.
The hook configures LightDM and prints a warning; `medium-live-setup` also
writes the GDM autologin because `/etc/gdm` exists.

## Test without root

```bash
python3 -m pytest tests/test_installer_medium_daemon.py
bats tests/bats/test-installer-medium.bats
bats tests/bats/test-installer-medium-frontends.bats
```
