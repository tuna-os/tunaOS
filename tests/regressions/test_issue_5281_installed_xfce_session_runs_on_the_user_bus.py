"""tunaOS#5281: the installed XFCE session on greetd runs on the user bus.

Shipped: xfce-greeter.sh pinned the XFCE wayland-sessions entry to
`startxfce4 --wayland xfwl4`, and greetd-gtkgreet.sh copied that line into
/etc/greetd/environments. startxfce4 in xfce4-session-4.21.0-1.el10 always
starts the compositor as `dbus-run-session -- xfwl4`. On an installed
yellowfin:xfce (image-installer run 46795115142) the desktop ran on a private
dbus-daemon in unconfined_dbusd_t, and xfce4-panel had
DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/dbus-..., not /run/user/UID/bus. On
that bus SELinux stops the exec of at-spi-bus-launcher (tunaOS#5269), so Orca
gets no AT-SPI bus, and apps do not share the user bus.

The test runs the session-entry block of the real xfce-greeter.sh on the
packaged Exec= line, then the gtkgreet session list awk of the real
greetd-gtkgreet.sh, then the session command that a login starts. The image
root has the real launcher from experiences/xfce/files. The PATH has
recording shims for dbus-run-session, dbus-launch, dbus-daemon and
startxfce4. The xinitrc of the root records its environment. The test holds
that the session starts no bus of its own and that the xinitrc gets the user
bus and the compositor.

Falsification: behavioural. On the unfixed tree the session command is
`startxfce4 --wayland xfwl4`, the startxfce4 shim records the call, and the
xinitrc never runs.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GREETER = REPO / "build_scripts/desktop/xfce-greeter.sh"
GTKGREET = REPO / "build_scripts/desktop/greetd-gtkgreet.sh"
LAUNCHER = REPO / "experiences/xfce/files/usr/libexec/tunaos/xfce-wayland-session"
BUS_STARTERS = ("dbus-run-session", "dbus-launch", "dbus-daemon", "startxfce4")
# The Exec= line that xfce4-session-4.21.0-1.el10 ships, and the line that the
# unfixed xfce-greeter.sh wrote.
PACKAGED_EXECS = ("startxfce4 --wayland", "startxfce4 --wayland xfwl4")


def _exe(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def short_tmp() -> Iterator[Path]:
    # A unix socket path must stay under 108 bytes; pytest's tmp_path can be longer.
    path = Path(tempfile.mkdtemp(prefix="t5281-"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _session_entry(root: Path, packaged_exec: str) -> None:
    """Run the session-entry block of xfce-greeter.sh against the root."""
    sessions = root / "usr/share/wayland-sessions"
    sessions.mkdir(parents=True)
    (sessions / "xfce-wayland.desktop").write_text(
        f"[Desktop Entry]\nName=Xfce Session (Wayland)\nExec={packaged_exec}\nType=Application\n"
    )
    text = GREETER.read_text()
    start = text.index('_xfce_wl_compositor=""')
    end = text.index("# The greetd config, gtkgreet")
    block = text[start:end].replace("/usr/share/wayland-sessions", str(sessions))
    env = {**os.environ, "PATH": f"{root / 'usr/bin'}:/usr/bin:/bin", "IS_FEDORA": "false"}
    subprocess.run(["bash", "-c", block], check=True, env=env)


def _gtkgreet_sessions(root: Path) -> list[str]:
    """The session list that greetd-gtkgreet.sh writes, from its own awk program."""
    text = GTKGREET.read_text()
    match = re.search(r"_GG_SESSIONS=\$\(awk -F= '(.*?)' \\\n", text, re.S)
    assert match, "the awk program of greetd-gtkgreet.sh was not found"
    entries = sorted((root / "usr/share/wayland-sessions").glob("*.desktop"))
    out = subprocess.run(
        ["awk", "-F=", match.group(1), *map(str, entries)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def _image(root: Path, log: Path, record: Path) -> None:
    """An EL10 XFCE root: xfwl4, the launcher, an xinitrc that records its env."""
    for name in BUS_STARTERS:
        _exe(root / "usr/bin" / name, f'#!/bin/sh\necho "{name} $*" >>"{log}"\nexit 0\n')
    _exe(root / "usr/bin/xfwl4", "#!/bin/sh\n")
    _exe(root / "usr/libexec/tunaos/xfce-wayland-session", LAUNCHER.read_text())
    _exe(
        root / "etc/xdg/xfce4/xinitrc",
        f'#!/bin/sh\nprintf "%s\\n" "DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS" '
        f'"XFCE4_SESSION_COMPOSITOR=$XFCE4_SESSION_COMPOSITOR" "XDG_SESSION_TYPE=$XDG_SESSION_TYPE" >"{record}"\n',
    )


@pytest.mark.parametrize("packaged_exec", PACKAGED_EXECS)
def test_the_gtkgreet_session_runs_xfce_on_the_user_bus(short_tmp: Path, packaged_exec: str) -> None:
    root = short_tmp / "root"
    log = short_tmp / "bus-starters.log"
    record = short_tmp / "xinitrc.env"
    _image(root, log, record)
    _session_entry(root, packaged_exec)
    sessions = _gtkgreet_sessions(root)
    assert len(sessions) == 1, sessions

    runtime = short_tmp / "run"
    runtime.mkdir(mode=0o700)
    bus = runtime / "bus"
    user_bus = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        user_bus.bind(str(bus))
        argv = shlex.split(sessions[0])
        if argv[0].startswith("/"):
            argv[0] = str(root / argv[0].lstrip("/"))
        home = short_tmp / "home"
        home.mkdir()
        env = {
            "PATH": f"{root / 'usr/bin'}:/usr/bin:/bin",
            "HOME": str(home),
            "XDG_RUNTIME_DIR": str(runtime),
            "TUNAOS_XFCE_ROOT": str(root),
        }
        subprocess.run(argv, env=env, check=False, capture_output=True, text=True, timeout=30)
    finally:
        user_bus.close()

    started = log.read_text() if log.exists() else ""
    assert started == "", f"the session {sessions[0]!r} started a bus of its own:\n{started}"
    assert record.exists(), f"the session {sessions[0]!r} never ran the XFCE xinitrc"
    seen = dict(line.split("=", 1) for line in record.read_text().splitlines())
    assert seen["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={bus}"
    assert seen["XFCE4_SESSION_COMPOSITOR"] == "xfwl4"
    assert seen["XDG_SESSION_TYPE"] == "wayland"
