"""tunaOS#5980: icefish KDE, COSMIC and niri had no browser, and niri only a terminal.

Icefish read nothing from tunaos.toml [flatpak_preinstall], and nixpkgs'
flatpak has no unit that runs `flatpak preinstall`. A declaration without that
unit installs nothing, so both are checked.

Falsification: static -- on the unfixed tree flake.nix does not read the list
and icefish-base.nix has no unit. The VM test (icefish/tests/install-boot.nix)
checks the unit and the declarations in the installed system.
"""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/lib"))
import flatpak_preinstall  # noqa: E402
import tunaos_config  # noqa: E402

CONFIG = tunaos_config.load()
ICEFISH = next(s for s in CONFIG["sibling_images"] if s["id"] == "icefish")
BASE = (ROOT / "icefish/modules/icefish-base.nix").read_text()


@pytest.mark.parametrize("desktop", [d.lower() for d in ICEFISH["desktops"]])
def test_every_desktop_gets_a_browser_and_a_store_from_flathub(desktop):
    """Flathub is the only remote Icefish registers."""
    apps = {a["id"] for a in flatpak_preinstall.apps(CONFIG, desktop) if a["remote"] == "flathub"}
    assert {"org.mozilla.firefox", "io.github.kolunmi.Bazaar"} <= apps


def test_the_flake_reads_the_shared_list_and_keeps_no_copy():
    flake = (ROOT / "flake.nix").read_text()
    assert "policy = config.flatpak_preinstall;" in flake
    assert "icefish.flatpaks = flatpaksOf flavor;" in flake
    for text in [flake, *(p.read_text() for p in (ROOT / "icefish/modules").rglob("*.nix"))]:
        assert "org.mozilla.firefox" not in text


def unit():
    start = BASE.index("systemd.services.flatpak-preinstall =")
    return BASE[start:BASE.index("virtualisation.podman.enable", start)]


def test_a_unit_runs_flatpak_preinstall_at_boot():
    text = unit()
    assert "/bin/flatpak preinstall -y" in text
    assert 'wantedBy = [ "multi-user.target" ];' in text
    # The boot must not wait for the download.
    assert "DefaultDependencies = false;" in text


def test_a_first_boot_without_a_network_tries_again():
    """`flatpak preinstall` exits 0 offline, so the connection is checked first."""
    text = unit()
    assert text.index("ExecStartPre") < text.index("ExecStart =")
    assert "https://dl.flathub.org/" in text
    assert 'Restart = "on-failure";' in text
    assert "StartLimitIntervalSec = 0;" in text


def test_niri_has_a_file_manager():
    assert "\n    nautilus\n" in (ROOT / "icefish/modules/desktops/niri.nix").read_text()
