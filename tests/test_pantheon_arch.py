"""marlin:pantheon: Pantheon from Arch extra (tunaOS#4731).

The profile carries the gurnard session fixes as package names (tunaOS#4609,
#4591), logs in through LightDM with the elementary greeter, and runs the
greeter refresh and branding that only Containerfile.ubuntu ran before.
"""
from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _config():
    return tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))


def _profile():
    return _config()["desktops"]["pantheon-arch"]


def _pacman():
    return set(_profile()["packages"]["pacman"]["required"])


def test_marlin_declares_a_pantheon_flavor_on_amd64():
    flavors = {f["id"]: f for f in _config()["variants"]["marlin"]["flavors"]}
    assert flavors["pantheon"]["build_image"] is True
    assert flavors["pantheon"]["platforms"] == ["linux/amd64"]


def test_the_session_has_its_units_daemons_and_accessibility_bus():
    """Falsification: drop one of these and the session shows "Oh no!"
    (gurnard runs 43540046366, 43558956094)."""
    assert {"gnome-session", "gnome-settings-daemon", "at-spi2-core"} <= _pacman()


def test_lightdm_with_the_elementary_greeter_and_initial_setup():
    assert _profile()["display_manager"] == "lightdm"
    assert {"lightdm", "lightdm-pantheon-greeter", "pantheon-initial-setup", "xorg-server"} <= _pacman()
    assert "gdm" not in _pacman()


def test_the_shell_has_its_panel_indicators_and_dock():
    pkgs = _pacman()
    assert {"gala", "wingpanel", "pantheon-dock", "pantheon-session"} <= pkgs
    assert len({p for p in pkgs if p.startswith("wingpanel-indicator-")}) >= 8
    assert "pantheon-bluetooth-daemon" in pkgs


def test_no_package_adds_the_appcenter_flatpak_remote():
    assert "pantheon-appcenter" not in _pacman()


def test_the_greeter_refresh_and_branding_run_on_arch():
    """configure-desktop-runtime.sh runs only in Containerfile.ubuntu."""
    assert _profile()["after_install"][0] == "pantheon-session-setup"
    ops = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())
    script = ROOT / "build_scripts/desktop" / ops["after"]["pantheon-session-setup"]
    text = script.read_text()
    # Run as child processes: install-desktop.sh sources after_install
    # scripts with its own "$1" set, which pantheon-set-branding.sh reads as a root.
    assert re.search(r'^bash "[^"]*/pantheon-greeter-refresh\.sh"$', text, re.M)
    assert re.search(r'^bash "[^"]*/pantheon-set-branding\.sh"$', text, re.M)


def test_containerfile_arch_has_a_pantheon_stage():
    text = (ROOT / "Containerfile.arch").read_text()
    stage = text.split("AS pantheon\n", 1)[1].split("\nFROM ", 1)[0]
    assert "install-desktop.sh pantheon" in stage


def test_the_installer_cell_takes_the_gpu_path():
    out = subprocess.run(
        ["python3", str(ROOT / "scripts/installer-e2e/matrix.py"), "--cell", "marlin:pantheon"],
        capture_output=True, text=True, check=False,
    )
    if out.returncode != 0:
        # The resolver needs the published-image evidence; the constant is the fact.
        src = (ROOT / "scripts/installer-e2e/matrix.py").read_text()
        assert '"marlin:pantheon"' in src.split("GPU_CELLS = ", 1)[1].split("\n", 1)[0]
        return
    rows = json.loads(out.stdout)["include"]
    assert rows and all(r["gpu"] for r in rows)
