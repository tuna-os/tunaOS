"""tunaOS#6569: hummingbird:gnome must ship the libappstream that its installer links.

The live medium's gnome-setup stopped with "libappstream.so.5: cannot open
shared object file", so no installer window and no readiness stamp appeared
(image-installer run 52766345781, CD and USB).

Falsification: structural. Remove "appstream" from
[desktops.gnome.packages.hummingbird] required in tunaos.toml, or
appstream-devel from the gnome-setup build, and this test fails.
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from lib import tunaos_config  # noqa: E402


def test_hummingbird_gnome_requires_appstream_while_gnome_setup_links_it():
    build = (ROOT / "installer-medium/frontends/gnome-setup/build.sh").read_text()
    assert "appstream-devel" in build
    data = tunaos_config.load(ROOT / "tunaos.toml")
    assert "appstream" in data["desktops"]["gnome"]["packages"]["hummingbird"]["required"]
