"""The test-only French keyboard lane of the installer e2e (tunaOS#5090).

`run_e2e.py --keyboard fr` installs with a French layout and then types at the
installed system as on a French keyboard, so that a disk unlock prompt that
did not get the layout refuses the passphrase. French, because the e2e
passphrase has no y or z: a US prompt accepts it typed as on a German keyboard.

SSH goes through the `ssh_run` of the caller.
"""

from __future__ import annotations

import shlex
import subprocess

from driver import DriverError

LAYOUTS = ("fr",)

# The QEMU qcodes name the US positions. These letters sit elsewhere in French.
_FR_MOVED = {"a": "q", "q": "a", "w": "z", "z": "w", "m": "semicolon"}


def layout_keys(text, layout=None):
    """The `Qmp.send_keys` keys that make the guest read TEXT under LAYOUT.

    With no LAYOUT this is `list(text)`, what the harness sends on a US guest.
    """
    if not layout:
        return list(text)
    if layout not in LAYOUTS:
        raise DriverError(f"no key table for the layout {layout!r}")
    keys = []
    for ch in text:
        low = ch.lower()
        if ch.isascii() and ch.isalpha():
            key = _FR_MOVED.get(low, low)
            keys.append(("shift", key) if ch.isupper() else key)
        elif ch.isascii() and ch.isdigit():
            keys.append(("shift", ch))
        elif ch == "-":
            keys.append("6")
        else:
            raise DriverError(f"no {layout} key for {ch!r}")
    return keys


# What the running X server types with, asked in the environment of the
# installer. localectl does not reload the server. A Wayland session has no
# such answer.
TYPING_LAYOUT = (
    'pid=$(pgrep -u "$(id -u)" -o -f "^/usr/bin/bootc-installer-") || { echo "no installer runs"; exit 1; }; '
    'mapfile -d "" E </proc/"$pid"/environ; '
    'printf "%s\\n" "${E[@]}" | grep -q "^WAYLAND_DISPLAY=" && { echo wayland; exit 0; }; '
    'env -i "${E[@]}" setxkbmap -query'
)


def _field(text, name):
    """The first value of the `name: a,b` line of localectl or setxkbmap."""
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == name:
            return value.strip().split(",")[0]
    return ""


def _guest(args, ssh_run, command, user="liveuser"):
    """(exit status, output) of the shell COMMAND in the guest; never raises."""
    try:
        return ssh_run(
            args.ssh_port, args.ssh_key, "bash -c " + shlex.quote(command), user=user, timeout=180
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, f"no answer: {exc}"


def set_live_keyboard(args, ssh_run, restart):
    """Give the live session args.keyboard and restart the installer. Error or None.

    The installer preselects its keyboard page from `localectl status` when it
    loads (tuna-os/installer shared/wizard/src/region.rs), and it loaded before
    the layout changed: RESTART() starts it again and returns an error or ""."""
    want = args.keyboard
    rc, out = _guest(args, ssh_run, f"sudo -n localectl set-keymap {shlex.quote(want)} && localectl status")
    got = _field(out, "VC Keymap"), _field(out, "X11 Layout")
    if rc != 0 or got != (want, want):
        return (
            f"localectl does not report the keyboard {want} (exit {rc}, "
            f"VC Keymap {got[0] or 'none'}, X11 Layout {got[1] or 'none'}): {out.strip()[-300:]}"
        )
    error = restart()
    return f"with the keyboard {want}: {error}" if error else None


def live_keys(args, ssh_run, send_keys):
    """SEND_KEYS for the installer pages of the live session.

    In the keyboard lane a character is typed only while the running X server
    still has the US layout: else the account would get an unknown password.
    """
    if not getattr(args, "keyboard", None):
        return send_keys

    def send(*keys):
        if any(isinstance(k, str) and len(k) == 1 for k in keys):
            rc, out = _guest(args, ssh_run, TYPING_LAYOUT)
            if rc != 0 or _field(out, "layout") != "us":
                raise DriverError(
                    "the installer page needs typed keys and the live session is not known to "
                    f"type US: not enrolling an unknown string (exit {rc}: {out.strip()[-200:]})"
                )
        send_keys(*keys)

    return send


# What the X server of the LightDM greeter types with. localectl only reports the
# configured layout; the server keeps the one it started with. Other greeters
# (GDM, regreet) are not X servers on :0 and give no answer.
GREETER_LAYOUT = "DISPLAY=:0 XAUTHORITY=/run/lightdm/root/:0 setxkbmap -query"


def greeter_layout(args, ssh_run, non_x_greeter=False):
    """The layout to type with at the greeter of the installed system, or None for US.

    non_x_greeter is True when the caller positively knows that the greeter is not
    an X server on :0 (GDM, regreet): only then does localectl stand in for it. A
    LightDM or unknown greeter whose X server cannot be queried raises DriverError.
    """
    want = getattr(args, "keyboard", None)
    if not want:
        return None
    rc, out = _guest(args, ssh_run, "localectl status", user="root")
    configured = _field(out, "X11 Layout") if rc == 0 else ""
    rc, out = _guest(args, ssh_run, GREETER_LAYOUT, user="root")
    running = _field(out, "layout") if rc == 0 else ""
    if running and running != configured:
        print(f"greeter X server has {running}, localectl says {configured or 'none'}")
    if not running and not non_x_greeter:
        raise DriverError(
            f"the greeter X server did not report its layout (exit {rc}): not typing the password for the keyboard {want}"
        )
    reported = running or configured
    if reported not in (want, "us"):
        raise DriverError(
            f"the greeter layout is {reported or 'unknown'}: not typing the password for the keyboard {want}"
        )
    layout = want if reported == want else None
    print(f"greeter keyboard: {layout or 'us'}")
    return layout
