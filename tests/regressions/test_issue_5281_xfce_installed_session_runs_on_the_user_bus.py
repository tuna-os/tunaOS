"""#5281: the installed EL10 XFCE session must not run on a private D-Bus.

startxfce4 --wayland wraps the compositor in dbus-run-session, so the session
gets its own dbus-daemon and org.a11y.Bus cannot start under SELinux (#5269).
xfce-greeter.sh must point the session entry at a launcher that uses the user bus.
"""

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "build_scripts/desktop/xfce-greeter.sh"


def test_session_entry_uses_the_user_bus_launcher():
    text = SCRIPT.read_text()
    assert '_xfce_wl_exec="${_xfce_wl_launcher} ${_xfce_wl_compositor}"' in text
    body = re.search(r"<<'XFCE_SESSION_EOF'\n(.*?)\nXFCE_SESSION_EOF", text, re.S).group(1)
    code = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))
    assert "dbus-run-session" not in code
    assert 'DBUS_SESSION_BUS_ADDRESS="unix:path=${bus}"' in code
    assert "XFCE4_SESSION_COMPOSITOR" in code
