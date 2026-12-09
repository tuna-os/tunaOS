"""tunaOS#5352: wolffish desktops with a screen reader ship DBus-1.0.typelib.

Atspi-2.0.typelib needs DBus-1.0.typelib, and Wolfi ships it only in
gobject-introspection-dev. wolffish:xfce had at-spi2-core and orca but not
that package: the image-installer AT-SPI driver could not load Atspi (a gi
importer traceback) and read no installer page on either lane (run
48306436044). Orca loads Atspi the same way.

Falsification: drop gobject-introspection-dev from the xfce apk list and the
test fails.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


@pytest.mark.parametrize("desktop", ["xfce", "tuna"])
def test_the_apk_list_ships_the_dbus_typelib_with_atspi(desktop):
    document = tunaos_config.load()
    policy = {k: document[k] for k in ("package_groups", "desktops")}
    required = tunaos_packages.resolve(policy, desktop, manager="apk", os_id="wolfi")["sections"][-1][1]["required"]
    assert "orca" in required
    assert "gobject-introspection-dev" in required
