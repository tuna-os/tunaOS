"""tunaOS#6260: wolffish:tuna starts the Tuna login screen under GDM.

The pinned wolfi-packages repository ships tuna-desktop 1.0.0_beta4 with the
greeter (tuna-os/tunaos-packages run 51831995533), but apk builds took the
shared tuna profile, whose after_install keeps GNOME Shell's greeter.

Falsification: drop [desktops.tuna-wolfi] or the apk arm of
tuna_greeter_contract and these fail.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_issue_6176_marlin_tuna_greeter import contract, hook, image, tunaos_config  # noqa: E402


def test_wolffish_runs_the_greeter_hook_in_place_of_the_theme():
    desktops = tunaos_config.load()["desktops"]
    wolfi = desktops["tuna-wolfi"]
    assert "tuna-greeter" in wolfi["after_install"]
    assert "tuna-gdm-theme" not in wolfi["after_install"]
    assert wolfi["display_manager"] == "gdm"
    assert "tuna-desktop" in wolfi["packages"]["apk"]["required"]
    # apk builds take tuna-wolfi, so a second list in tuna would be dead.
    assert "apk" not in desktops["tuna"]["packages"]


def test_apk_hook_output_passes_the_contract(tmp_path):
    root = image(tmp_path)
    assert hook(root).returncode == 0
    result = contract(root, "apk")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("package", [True, False])
def test_contract_requires_the_greeter_on_wolffish(tmp_path, package):
    assert contract(image(tmp_path, package=package), "apk").returncode != 0
