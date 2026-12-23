"""tunaOS#5425: marlin:tuna installs one served tuna-desktop with GDM's login screen.

Build Marlin run 51023904440 failed marlin:tuna on amd64 and arm64. The Arch
index serves one version of a package, and the exact 1.0.0beta.3-1 pin stopped
resolving when beta.4 replaced it. beta.4 also ships /usr/bin/tuna-greeter,
inactive, so the desktop contract must accept it until a drop-in starts it.

Falsification: Structural for the pin — put 1.0.0beta.3-1 back in one of the
two pacman lists or in the README and the first test fails. Remove the cell name
from a README paragraph that names a package and the second fails, because the
bases do not install the same release. Behavioural for the
greeter — the contract function runs on scratch trees, and the drop-in tree
fails only because of the drop-in.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "experiences/tuna/README.md"
CONTRACT = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
DROP_IN = "systemd/user/gnome-session@gnome-login.target.d/gnome-login.session.conf"


def load_config():
    spec = importlib.util.spec_from_file_location("tunaos_config", ROOT / "scripts/lib/tunaos_config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load()


def pacman_pin(profile):
    required = load_config()["desktops"][profile]["packages"]["pacman"]["required"]
    pins = [name for name in required if name.split("=")[0] == "tunaos/tuna-desktop"]
    assert len(pins) == 1
    return pins[0]


def test_both_pacman_lists_and_the_readme_name_the_same_exact_pin():
    pin = pacman_pin("tuna")
    assert re.fullmatch(r"tunaos/tuna-desktop=[^=]+-\d+", pin), "the pin must be exact"
    assert pacman_pin("tuna-arch") == pin
    assert set(re.findall(r"tunaos/tuna-desktop=[\w.]+-\d+", README.read_text())) == {pin}


def test_each_readme_paragraph_about_a_package_names_its_cell():
    """The bases pin different releases, so a version without a cell misleads."""
    package = re.compile(r"tuna-desktop[-=]1\.0\.0[~_]?beta")
    paragraphs = [line for line in README.read_text().splitlines() if package.search(line)]
    assert paragraphs
    for paragraph in paragraphs:
        assert re.search(r"`[a-z]+:tuna(-[a-z]+)?`", paragraph), f"no cell named: {paragraph[:120]}"


def greeter_contract(root):
    function = re.search(r"^tuna_greeter_contract\(\) \{\n.*?^\}$", CONTRACT.read_text(), re.MULTILINE | re.DOTALL).group(0)
    body = (
        "set -euo pipefail\ntuna_installed_file_owner() { echo tuna-desktop; }\n"
        f'{function}\ntuna_greeter_contract pacman "$1"'
    )
    return subprocess.run(["bash", "-c", body, "contract", str(root)], check=False, capture_output=True, text=True)


def install_inactive_greeter(root):
    for name in ("tuna-greeter", "tuna-x11-frames"):
        program = root / "usr/bin" / name
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("#!/bin/sh\necho 1.0.0-beta.4\n")
        program.chmod(0o755)
    unit = root / "usr/lib/systemd/user/tuna-greeter.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/usr/bin/tuna-compositor --greeter\n")


def test_a_package_without_a_greeter_passes(tmp_path):
    assert greeter_contract(tmp_path).returncode == 0


@pytest.mark.parametrize("directory", ["etc", "usr/lib"])
def test_only_an_activated_greeter_fails(tmp_path, directory):
    install_inactive_greeter(tmp_path)
    inactive = greeter_contract(tmp_path)
    assert inactive.returncode == 0, inactive.stderr

    drop_in = tmp_path / directory / DROP_IN
    drop_in.parent.mkdir(parents=True)
    drop_in.write_text("[Unit]\nRequires=tuna-greeter.service\n")
    active = greeter_contract(tmp_path)
    assert active.returncode != 0
    assert str(drop_in) in active.stderr
