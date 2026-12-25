"""tunaOS#6176: marlin:tuna starts the Tuna login screen under GDM.

The published marlin:tuna image still showed GNOME Shell's greeter, so
tuna-desktop's V-LOCK-USER-SWITCH lane could not run. Only marlin pins a
tuna-desktop release that ships the greeter (beta.4), so only the tuna-arch
profile runs the hook. The other bases pin beta.3 and keep the GDM theme.

Falsification: behavioural. The hook and the contract run on scratch trees.
Without the hook, or with a contract that rejects the active greeter, they
fail.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config  # noqa: E402

HOOK = ROOT / "build_scripts/desktop/tuna-greeter.sh"
CONTRACT = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
DROP_IN = "systemd/user/gnome-session@gnome-login.target.d/gnome-login.session.conf"
VENDOR = "# GDM\n[Unit]\nRequires=org.gnome.Shell@gdm.service\nRequires=gsd.target\n"
PACKAGED = "# Tuna\n[Unit]\nRequires=tuna-greeter.service\nRequires=gsd.target\n"


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


def image(root, *, vendor=True, package=True):
    if vendor:
        write(root / "usr/lib" / DROP_IN, VENDOR)
    if package:
        for name in ("tuna-greeter", "tuna-x11-frames"):
            write(root / "usr/bin" / name, "#!/bin/sh\necho 1.0.0-beta.4\n", 0o755)
        write(root / "usr/lib/systemd/user/tuna-greeter.service",
              "[Service]\nExecStart=/usr/bin/tuna-compositor --greeter\n")
        write(root / "usr/share/tuna-desktop/greeter/gnome-login.session.conf", PACKAGED)
    return root


def hook(root):
    env = dict(os.environ, TUNAOS_TUNA_GREETER_ROOT=str(root))
    return subprocess.run(["bash", "-euo", "pipefail", str(HOOK)], env=env, capture_output=True, text=True)


def contract(root, backend="pacman"):
    function = re.search(r"^tuna_greeter_contract\(\) \{\n.*?^\}$", CONTRACT.read_text(), re.M | re.S).group(0)
    body = (
        "set -euo pipefail\ntuna_installed_file_owner() { echo tuna-desktop; }\n"
        f'{function}\ntuna_greeter_contract "$1" "$2" || exit 1'
    )
    return subprocess.run(["bash", "-c", body, "contract", backend, str(root)], capture_output=True, text=True)


def test_only_marlin_runs_the_greeter_hook_in_place_of_the_theme():
    desktops = tunaos_config.load()["desktops"]
    arch = desktops["tuna-arch"]["after_install"]
    assert "tuna-greeter" in arch and "tuna-gdm-theme" not in arch
    shared = desktops["tuna"]["after_install"]
    assert "tuna-gdm-theme" in shared and "tuna-greeter" not in shared


def test_hook_output_passes_the_contract(tmp_path):
    root = image(tmp_path)
    result = hook(root)
    assert result.returncode == 0, result.stderr
    assert (root / "etc" / DROP_IN).read_text() == PACKAGED
    result = contract(root)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("package", [True, False])
def test_contract_requires_the_greeter_on_marlin(tmp_path, package):
    assert contract(image(tmp_path, package=package)).returncode != 0


def test_contract_rejects_an_edited_drop_in(tmp_path):
    root = image(tmp_path)
    write(root / "etc" / DROP_IN, PACKAGED + "Requires=other.target\n")
    assert contract(root).returncode != 0


def test_other_bases_must_not_activate_the_greeter(tmp_path):
    root = image(tmp_path)
    assert hook(root).returncode == 0
    assert contract(root, "rpm").returncode != 0


def test_hook_keeps_gnome_shell_on_gdm_48(tmp_path):
    root = image(tmp_path, vendor=False, package=False)
    write(root / "usr/lib" / DROP_IN.replace("gnome-login.session.conf", "session.conf"), "[Unit]\n")
    assert hook(root).returncode == 0
    assert not (root / "etc" / DROP_IN).exists()
    assert contract(root).returncode == 0


def test_hook_fails_without_the_packaged_greeter(tmp_path):
    root = image(tmp_path, package=False)
    assert hook(root).returncode != 0
    assert not (root / "etc" / DROP_IN).exists()
