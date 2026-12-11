"""tunaOS#5352/#5353: wolffish desktops with a screen reader ship the GLib typelibs.

Atspi-2.0.typelib needs GObject-2.0.typelib (and GLib, Gio). Since GLib 2.80
glib builds those typelibs itself, and Wolfi ships them in glib-gir, not in
gobject-introspection-dev. wolffish:xfce had gobject-introspection-dev and
still failed: the e2e AT-SPI driver stopped on "Typelib file for namespace
'GObject', version '2.0' not found" and read no installer page on either lane
(image-installer run 48614977813). Orca loads Atspi the same way.

Falsification: drop glib-gir from the xfce or niri apk list and that case fails.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


@pytest.mark.parametrize("desktop", ["xfce", "niri"])
def test_the_apk_list_ships_the_glib_typelibs_with_atspi(desktop):
    document = tunaos_config.load()
    policy = {k: document[k] for k in ("package_groups", "desktops")}
    required = tunaos_packages.resolve(policy, desktop, manager="apk", os_id="wolfi")["sections"][-1][1]["required"]
    assert "at-spi2-core" in required and "orca" in required
    assert "glib-gir" in required
