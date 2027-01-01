"""tunaOS#5126: an xinitrc that ignores XFCE4_SESSION_COMPOSITOR.

Shipped: xfce4-session 4.21.3 removed XFCE4_SESSION_COMPOSITOR from the
xinitrc, which now ends in `exec xfce4-session`. The XFCE live launcher named
the compositor only through that variable, so no compositor started. On
brussels:xfce (image-installer run 52637888595, USB and CD) greetd restarted
the session about every second with `xfce4-session: Cannot open display: .`,
and stage 1 failed.

The test runs the real launcher against both xinitrc forms. It records which
program ends up running.

Falsification: behavioural. On the unfixed tree the new-form xinitrc runs
xfce4-session with no compositor.
"""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parents[2] / "installer-medium/frontends/xfce/wayland-session"

# The last lines of the xinitrc of xfce4-session 4.21.0 and 4.21.3.
READS_VARIABLE = 'exec ${XFCE4_SESSION_COMPOSITOR:-xfce4-session}\n'
IGNORES_VARIABLE = 'exec xfce4-session\n'


def _run(tmp_path: Path, xinitrc: str, *compositor: str):
    root = tmp_path / "root"
    (root / "etc/xdg/xfce4").mkdir(parents=True)
    (root / "etc/xdg/xfce4/xinitrc").write_text(xinitrc)
    shims = tmp_path / "shims"
    shims.mkdir()
    record = tmp_path / "started"
    for name in ("xfwl4", "labwc", "xfce4-session"):
        shim = shims / name
        shim.write_text(f'#!/bin/sh\necho "{name} $* $DBUS_SESSION_BUS_ADDRESS" >> "{record}"\n')
        shim.chmod(0o755)
    runtime = tmp_path / "run"
    runtime.mkdir()
    bus = socket.socket(socket.AF_UNIX)
    bus.bind(str(runtime / "bus"))
    try:
        proc = subprocess.run(
            ["sh", str(LAUNCHER), *compositor],
            env={"PATH": f"{shims}:/usr/bin:/bin", "HOME": str(tmp_path),
                 "XDG_RUNTIME_DIR": str(runtime), "MEDIUM_LIVE_ROOT": str(root)},
            capture_output=True, text=True, check=False, timeout=60,
        )
    finally:
        bus.close()
    started = record.read_text().splitlines() if record.exists() else []
    return proc, started, f"unix:path={runtime}/bus"


@pytest.mark.parametrize("xinitrc", [READS_VARIABLE, IGNORES_VARIABLE], ids=["4.21.0", "4.21.3"])
def test_the_compositor_starts_on_the_user_bus(tmp_path, xinitrc):
    proc, started, bus = _run(tmp_path, xinitrc, "xfwl4")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert [line.split() for line in started] == [["xfwl4", bus]]


def test_a_compositor_that_starts_no_session_is_refused(tmp_path):
    """labwc starts no xfce4-session by itself: fail instead of an empty desktop."""
    proc, started, _ = _run(tmp_path, IGNORES_VARIABLE, "labwc")
    assert proc.returncode != 0
    assert started == []
