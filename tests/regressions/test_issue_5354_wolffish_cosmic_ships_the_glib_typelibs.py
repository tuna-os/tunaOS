"""tunaOS#5354: wolffish:cosmic ships the typelibs that Atspi loads.

The installer was on screen, but image-installer run 53109601687 read no page
on either lane: the guest's `from gi.repository import Atspi` stopped on
"Typelib file for namespace 'GObject', version '2.0' not found", and the run
ended with "the install did not start after 0 steps; last page: []". Orca
loads Atspi the same way. The Wolfi xfce and niri lists already had these
packages (tunaOS#5352); the cosmic list did not.

Falsification: drop one of the three names from the cosmic-wolfi apk list.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


@pytest.mark.parametrize(
    "package",
    [
        "at-spi2-core",  # Atspi-2.0.typelib
        "glib-gir",  # GLib-2.0, GObject-2.0 and Gio-2.0.typelib
        "gobject-introspection-dev",  # pulls DBus-1.0.typelib
    ],
)
def test_the_cosmic_apk_list_ships_what_atspi_loads(package):
    document = tunaos_config.load()
    policy = {k: document[k] for k in ("package_groups", "desktops")}
    sections = tunaos_packages.resolve(policy, "cosmic-wolfi", manager="apk", os_id="wolfi")["sections"]
    assert package in sections[-1][1]["required"]
