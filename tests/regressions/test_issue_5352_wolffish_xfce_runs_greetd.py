"""tunaOS#5352: wolffish:xfce must enable greetd, not the xfce profile's gdm.

The xfce profile names gdm, and each package family that runs another display
manager overrides it in its own section (el10 greetd, zypper and Fedora
lightdm). An apk section could carry only `required` and `include`, so
wolffish:xfce resolved to gdm. Wolfi has no gdm in the xfce set, and its unit
presets enable greetd, which claims display-manager.service. install-desktop.sh
then refuses to link a second display manager and stops the build (tunaOS#5257).

apk sections now take `display_manager`, the xfce apk section names greetd,
and install-desktop.sh reads a map-shaped apk section as the zypper path does.

Falsification: drop `display_manager` from the apk allow-list, the xfce apk
section, or the `!!map` branch in install-desktop.sh, and a test fails.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


def _policy():
    document = tunaos_config.load()
    return {k: document[k] for k in ("package_groups", "desktops")}


def test_wolffish_xfce_resolves_to_greetd():
    result = tunaos_packages.resolve(_policy(), "xfce", manager="apk", os_id="wolfi")
    assert result["family"] == "apk"
    assert result["display_manager"] == "greetd"
    required = set(result["sections"][-1][1]["required"])
    # greetd runs gtkgreet under cage; xfwl4 is the compositor.
    assert {"greetd", "gtkgreet", "cage", "xfwl4", "xfce4-session", "thunar",
            "xdg-desktop-portal-gtk", "orca"} <= required


def test_an_apk_section_may_name_a_display_manager_and_nothing_unknown():
    document = _policy()
    tunaos_packages.validate(document)
    document["desktops"]["xfce"]["packages"]["apk"]["repos"] = []
    with pytest.raises(tunaos_packages.PolicyError, match="known fields"):
        tunaos_packages.validate(document)


def test_install_desktop_reads_a_map_shaped_apk_section():
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text(encoding="utf-8")
    branch = text[text.index('if [[ "${_TD_OS}" == "apk" ]]; then'):]
    branch = branch[:branch.index("apk add --no-cache")]
    assert "'.packages.apk | type'" in branch
    assert "'.packages.apk.packages[]'" in branch
    assert "'.packages.apk[]'" in branch
