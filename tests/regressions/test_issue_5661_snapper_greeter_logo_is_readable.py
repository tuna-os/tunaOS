"""Issue #5661: the Snapper GNOME greeter drew its top bar and no login dialog.

Run 51796566060, both lanes: ``LoginDialog._init`` threw ``Argument child may
not be null`` in ``_updateLogo``. Ubuntu's gnome-shell loads the login logo
synchronously, gets NULL for a file it cannot open, and the dialog is never
built. The greeter is gnome-shell in the ubuntu-desktop-session snap. That
snap's layout binds /usr/share/backgrounds from gnome-desktop-runtime, and not
/usr/share/pixmaps, where the branded logo was.

Falsification: behavioral. Point the ``logo`` key that snapper/branding.py
writes, and the snap-files.tsv row of that file, back at /usr/share/pixmaps and
this test fails.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# `layout:` of canonical/ubuntu-desktop-session-snap at the commit in
# snapper/snaps/ubuntu-desktop-session/upstream.env: the image directory the
# greeter reads from the runtime snap as a whole.
BOUND_FROM_RUNTIME = "/usr/share/backgrounds/"


def test_the_greeter_can_open_the_login_logo(tmp_path):
    subprocess.run([sys.executable, "-I", str(ROOT / "snapper/branding.py"), "--root", str(ROOT), "--out", str(tmp_path)],
                   check=True, capture_output=True, text=True)
    override = (tmp_path / "95_branding.gschema.override").read_text()
    path = re.search(r"^\[org\.gnome\.login-screen\]\nlogo='([^']+)'$", override, re.M).group(1)
    assert path.startswith(BOUND_FROM_RUNTIME), f"{path} is not in the greeter's mount namespace"

    rows = [line.split("\t") for line in (tmp_path / "snap-files.tsv").read_text().splitlines()]
    sources = [src for snap, dest, src in rows if snap == "gnome-desktop-runtime" and f"/{dest}" == path]
    assert sources, f"no file is put at {path} in gnome-desktop-runtime"
    assert (tmp_path / sources[0]).is_file()
