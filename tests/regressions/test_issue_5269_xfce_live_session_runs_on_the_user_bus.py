"""tunaOS#5269: the XFCE live session on greetd runs on the user bus.

Shipped: the 50-xfce-session hook of the installer medium wrote the greetd
command `dbus-run-session startxfce4 --wayland xfwl4`, and startxfce4 wraps the
compositor in a second `dbus-run-session`. The session got a private
dbus-daemon. On yellowfin:xfce (image-installer run 46740181395) that daemon
runs as unconfined_dbusd_t, the EL10 policy changes its exec of
at-spi-bus-launcher (gnome_atspi_exec_t) to gnome_atspi_t, and unconfined_r
may not hold gnome_atspi_t. execve fails with EACCES:

    Activated service 'org.a11y.Bus' failed: Failed to execute program
    org.a11y.Bus: Permission denied

The installer had no AT-SPI tree, and installer-pages failed with "the install
did not start after 0 steps; last page: []". The e2e driver also reads the tree
through $XDG_RUNTIME_DIR/bus, so a private bus hides the app from it.

The test runs the real hook against a greetd image root, then runs the greetd
command that the hook wrote. The PATH has recording shims for dbus-run-session,
dbus-launch, dbus-daemon and startxfce4. The xinitrc of the root records its
environment. The test holds that the session starts no session bus of its own
and that the xinitrc gets the user bus and the compositor.

Falsification: behavioural. On the unfixed tree the command starts with
dbus-run-session, the shim records the call, and the xinitrc never runs.
"""

from __future__ import annotations

import os
import shlex
import socket
import subprocess
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FRONTENDS = REPO / "installer-medium" / "frontends"
LAUNCHER = "/usr/lib/medium-live/xfce-wayland-session"
BUS_STARTERS = ("dbus-run-session", "dbus-launch", "dbus-daemon", "startxfce4")


def _exe(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def _image(root: Path) -> None:
    """A root that starts greetd and ships xfwl4 and the XFCE xinitrc."""
    unit = root / "usr/lib/systemd/system/greetd.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/usr/bin/greetd\n")
    alias = root / "etc/systemd/system/display-manager.service"
    alias.parent.mkdir(parents=True)
    alias.symlink_to("/usr/lib/systemd/system/greetd.service")
    for pam in ("greetd", "greetd-greeter"):
        (root / "etc/pam.d").mkdir(parents=True, exist_ok=True)
        (root / "etc/pam.d" / pam).write_text("")
    _exe(root / "usr/bin/xfwl4", "#!/bin/sh\n")
    _exe(root / "usr/bin/startxfce4", "#!/bin/sh\n")
    _exe(root / "usr/bin/dbus-run-session", "#!/bin/sh\n")
    (root / "var/home/liveuser").mkdir(parents=True)
    # The medium has the launcher that xfce/install.sh stages.
    _exe(root / LAUNCHER.lstrip("/"), (FRONTENDS / "xfce" / "wayland-session").read_text())
    # The xinitrc records the environment that the session starts with.
    _exe(
        root / "etc/xdg/xfce4/xinitrc",
        # Like the 4.21.0 xinitrc, it names XFCE4_SESSION_COMPOSITOR (#5126).
        '#!/bin/sh\n: "$XFCE4_SESSION_COMPOSITOR"\nenv > "$XINITRC_RECORD"\n',
    )


def _greetd_command(tmp_path: Path) -> tuple[Path, list[str]]:
    root = tmp_path / "root"
    _image(root)
    env = {
        **os.environ,
        "MEDIUM_LIVE_ROOT": str(root),
        "MEDIUM_LIVE_HOME": "/var/home/liveuser",
        "MEDIUM_LIVE_LIB": str(FRONTENDS / "live-greeter.sh"),
    }
    proc = subprocess.run(
        ["bash", str(FRONTENDS / "xfce" / "live-setup"), "liveuser"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    config = tomllib.loads((root / "etc/greetd/config.toml").read_text())
    command = shlex.split(config["initial_session"]["command"])
    assert command == shlex.split(config["default_session"]["command"])
    return root, command


def test_greetd_session_starts_no_private_bus(tmp_path):
    root, command = _greetd_command(tmp_path)
    # systemd-cat -t TAG env NAME=VALUE... PROGRAM ARGS...: run from env on.
    assert command[:3] == ["systemd-cat", "-t", "medium-live-session"], command
    argv = command[3:]
    assert argv[0] == "env", command

    calls = tmp_path / "calls"
    shims = tmp_path / "shims"
    for name in BUS_STARTERS:
        _exe(shims / name, f'#!/bin/sh\necho "{name} $*" >> "{calls}"\nexit 99\n')
    runtime = tmp_path / "run-user"
    runtime.mkdir(mode=0o700)
    bus = socket.socket(socket.AF_UNIX)
    bus.bind(str(runtime / "bus"))
    record = tmp_path / "xinitrc.env"
    # The launcher is the in-image path; the test runs the copy in the root.
    argv = [str(root / a.lstrip("/")) if a == LAUNCHER else a for a in argv]
    # env NAME=VALUE: the command sets PATH. The shims come first.
    argv = [
        f"PATH={shims}:{a.split('=', 1)[1]}" if a.startswith("PATH=") else a for a in argv
    ]
    clean = {
        "HOME": str(tmp_path),
        "XDG_RUNTIME_DIR": str(runtime),
        "MEDIUM_LIVE_ROOT": str(root),
        "XINITRC_RECORD": str(record),
        "PATH": f"{shims}:/usr/bin:/bin",
    }
    try:
        proc = subprocess.run(argv, env=clean, capture_output=True, text=True, check=False, timeout=60)
    finally:
        bus.close()
    assert not calls.exists(), f"the session started its own bus: {calls.read_text()}"
    assert proc.returncode == 0, proc.stdout + proc.stderr
    seen = dict(line.split("=", 1) for line in record.read_text().splitlines() if "=" in line)
    assert seen["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={runtime}/bus"
    assert seen["XFCE4_SESSION_COMPOSITOR"] == "xfwl4"
    assert seen["XDG_SESSION_TYPE"] == "wayland"
    # tunaOS#4768: the live session keeps the legacy KMS path of xfwl4.
    assert seen["SMITHAY_USE_LEGACY"] == "1"


def test_launcher_refuses_a_session_with_no_user_bus(tmp_path):
    """No user bus socket: the launcher fails and starts nothing."""
    root = tmp_path / "root"
    _image(root)
    record = tmp_path / "xinitrc.env"
    runtime = tmp_path / "run-user"
    runtime.mkdir()
    proc = subprocess.run(
        [str(root / LAUNCHER.lstrip("/")), "xfwl4"],
        env={
            "PATH": "/usr/bin:/bin",
            "XDG_RUNTIME_DIR": str(runtime),
            "MEDIUM_LIVE_ROOT": str(root),
            "XINITRC_RECORD": str(record),
        },
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode != 0
    assert "user bus" in proc.stderr
    assert not record.exists()

