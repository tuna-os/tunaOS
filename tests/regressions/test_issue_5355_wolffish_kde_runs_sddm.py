"""tunaOS#5355: wolffish:kde runs SDDM on the Wolfi KDE stack.

wolffish builds every flavor from tunaos.toml. The kde flavor needs three
things to build: an apk section in the kde profile (Wolfi has no KDE, so the
names come from tuna-os/tunaos-packages wolfi/recipes), a `kde` target in
Containerfile.wolfi, and the flavor entry. The apk section names SDDM, as the
profile does, so install-desktop.sh enables sddm.service and nothing else.

melange records only shared-library dependencies. KWin, the Plasma shell's QML
modules, the platform plugins and the portal are loaded at run time, so the
list must name them; an image with plasma-desktop alone starts no session.

Falsification: drop the apk section, its display_manager, kwin,
plasma-workspace, qt6-qtbase-x11 or xdg-desktop-portal-kde from it, the
Containerfile target, or the flavor, and a test fails.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


def _policy():
    document = tunaos_config.load()
    return {k: document[k] for k in ("package_groups", "desktops")}


def test_wolffish_kde_resolves_to_sddm_and_the_plasma_session():
    result = tunaos_packages.resolve(_policy(), "kde", manager="apk", os_id="wolfi")
    assert result["family"] == "apk"
    assert result["display_manager"] == "sddm"
    required = set(result["sections"][-1][1]["required"])
    # The pieces loaded at run time, which no shared-library dependency pulls in.
    assert {"sddm", "kwin", "plasma-workspace", "plasma-desktop", "qt6-qtbase-x11",
            "qt6-qtwayland", "xdg-desktop-portal-kde", "kf6-kirigami", "breeze",
            "polkit-kde-agent-1", "orca"} <= required
    # orca and the AT-SPI clients import GObject through python gi; Wolfi ships
    # GObject-2.0.typelib in glib-gir only (image-installer run 48892446299).
    assert "glib-gir" in required


def test_containerfile_wolfi_has_a_kde_target():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    assert "\nFROM desktop AS kde\n" in text


def test_wolffish_has_a_kde_flavor():
    flavors = tunaos_config.load()["variants"]["wolffish"]["flavors"]
    assert "kde" in {flavor["id"] for flavor in flavors}
