"""tunaOS#6122: GNOME Settings > Apps was empty on marlin.

Arch builds gnome-control-center with libmalcontent and leaves `malcontent`,
which carries the AccountsService interfaces, as an optional dependency.
Without it Settings > Apps lists no app (VM run of 2026-10-30,
tuna-os/tuna-desktop#361). Since then the images got it only as a dependency
of gnome-initial-setup, so a change to that package could remove it again.
Every pacman profile that installs gnome-control-center must name it: the
pacman install then stops the build when it is not available.

Falsification: structural -- remove "malcontent" from a pacman list in
tunaos.toml that has gnome-control-center, and the test for it fails.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages

PRIMARY = tunaos_config.load()
DOCUMENT = {key: PRIMARY[key] for key in ("package_groups", "desktops")}
SETTINGS_PROFILES = {
    name: profile["packages"]["pacman"]
    for name, profile in tunaos_packages.legacy_profiles(DOCUMENT).items()
    if "gnome-control-center" in profile["packages"].get("pacman", [])
}


def test_the_marlin_gnome_settings_profiles_are_covered():
    # tuna-arch is the profile marlin:tuna builds from; tuna is its fallback.
    assert {"gnome-arch", "tuna", "tuna-arch"} <= set(SETTINGS_PROFILES)


@pytest.mark.parametrize("profile", sorted(SETTINGS_PROFILES))
def test_gnome_settings_comes_with_malcontent(profile):
    assert "malcontent" in SETTINGS_PROFILES[profile]
