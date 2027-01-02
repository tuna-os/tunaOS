# Switching from another desktop

`bootc switch`, a rebase and Escape Hatch's migration keep your `/etc`,
`/var` and home folder. Some of what they keep belongs to the old desktop and
can stop the new one from starting.

## Which images could stop

The link that fails is `/etc/systemd/system/display-manager.service`. Ohio
enables GDM through that link only, so a switch that kept the old one showed no
login screen. The TunaOS images tested (`bonito:gnome`, `bonito:kde`) also
enable their login screen in `graphical.target.wants`. A `bootc switch` to them
showed a login screen even without the repair, with `display-manager.service`
inactive. The repair sets that unit right and covers the rest of the table.

## What the image repairs at boot

| Left over | What you saw | What the image does |
| --- | --- | --- |
| `display-manager.service` names a login screen the image does not have | Black screen or console, no login | Starts the image's own login screen. `/etc` is not changed |
| The image's login screen is masked, and the link above is broken | The same | Ignores the mask for this case |
| `default.target` names a target that is not installed | Console | Boots to `graphical.target` |
| `/etc/passwd` and `/etc/group` lack the image's greeter account | Login screen crashes | Creates the missing system accounts with `systemd-sysusers` |
| The greeter's folder in `/var/lib`, or a file in it, belongs to another user id | Login screen crashes | Gives it back, for accounts the image declares as users |
| `/etc/X11/default-display-manager` names a program that is not installed, or not the one the repair started (Debian, Ubuntu) | Login screen refuses to start | Replaces it and keeps `default-display-manager.before-switch` |

A login screen that you chose and that the image has stays as it is. So does a
masked or removed `display-manager.service`.

The parts:

- `system_files/usr/lib/systemd/system-generators/tunaos-login-screen` for the
  unit links. It writes only under `/run`.
- `system_files/usr/libexec/tunaos/login-screen-repair` and
  `tunaos-login-screen.service` for accounts and files.
- `build_scripts/record-login-screen.sh`, which records at build time which
  login screen the image ships.

Ohio has the same repair as `ohio-login-screen`.

## How it is tested

`.github/workflows/desktop-switch-vm.yml` installs Aurora or Bluefin in a VM,
makes the login-screen link a local change, and runs `bootc switch`. It first
switches without the repair: Ohio's run must then show no login screen, and the
TunaOS runs record what they see. With the repair the image's login screen must
come up, and the user, hostname and `/etc` settings must stay.

## Not covered

- Real hardware, Apple Silicon included. CI boots x86-64 VMs only.
- Switching from a package-based system. Escape Hatch moves those, and the
  same repair runs on the result, but CI does not test that path here.
- The session a user last chose, autologin settings that name the old
  session, and per-user settings in the home folder.
- A local unit file in `/etc` for a login screen whose program is gone.
