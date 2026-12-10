"""tunaOS#5353: wolffish:niri ships DBus-1.0.typelib with its screen reader.

Atspi-2.0.typelib needs DBus-1.0.typelib, which Wolfi ships only in
gobject-introspection-dev. wolffish:xfce lacked it, and the AT-SPI driver and
Orca could not load Atspi (image-installer run 48306436044).

Falsification: drop gobject-introspection-dev from the niri apk list and the
test fails.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


def test_the_niri_apk_list_ships_the_dbus_typelib_with_atspi():
    document = tunaos_config.load()
    policy = {k: document[k] for k in ("package_groups", "desktops")}
    required = tunaos_packages.resolve(policy, "niri", manager="apk", os_id="wolfi")["sections"][-1][1]["required"]
    assert "orca" in required
    assert "gobject-introspection-dev" in required
