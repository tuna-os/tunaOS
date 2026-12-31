"""The installer makes the account on a desktop that has no first-boot setup.

The Rune installers of tuna-os/installer show the account page only for a
recipe with a `user` step (`System::asks`). Without the step, such an install
leaves nobody to sign in as (tunaOS#6510).
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WRITER = (ROOT / "build_scripts/90-image-info.sh").read_text()
TEMPLATE = ROOT / "system_files/etc/bootc-installer/recipe.json"


def write_recipe(path, flavor):
    """Run the two parts of 90-image-info.sh that decide and write the step."""
    case = re.search(r'\tRECIPE_ACCOUNT="keep"\n.*?\n\tesac\n', WRITER, re.DOTALL).group()
    account = subprocess.run(
        ["bash", "-euc", f'{case}\necho "$RECIPE_ACCOUNT"'],
        env={"IMAGE_FLAVOR": flavor, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=True,
    ).stdout.strip()
    call = re.search(r'\tpython3 - "\$\{RECIPE_FILE\}"([^\n]*)<<\'PYEOF\'\n(.*?)\nPYEOF\n', WRITER, re.DOTALL)
    words = re.findall(r'"\$\{(\w+)\}"', call.group(1))
    assert words[-1] == "RECIPE_ACCOUNT"
    values = {"RECIPE_ACCOUNT": account, "RECIPE_IMGREF": "ghcr.io/tuna-os/x:y"}
    subprocess.run(
        [sys.executable, "-", str(path), *(values.get(w, "Name") for w in words)],
        input=call.group(2), text=True, check=True,
    )
    return json.loads(path.read_text())["steps"]


@pytest.fixture
def recipe(tmp_path):
    path = tmp_path / "recipe.json"
    path.write_text(TEMPLATE.read_text())
    return path


@pytest.mark.parametrize("flavor", ["kde", "kde-nvidia", "cosmic", "niri", "xfce", "xfce-hwe"])
def test_the_installer_makes_the_account(recipe, flavor):
    steps = write_recipe(recipe, flavor)
    assert steps["user"] == {"template": "user"}
    assert {"welcome", "image", "disk", "encryption"} < set(steps)


@pytest.mark.parametrize("flavor", ["gnome", "gnome-hwe", "tuna", "pantheon"])
def test_the_first_boot_makes_the_account(recipe, flavor):
    assert "user" not in write_recipe(recipe, flavor)


def test_an_overlay_keeps_the_step_of_its_desktop(recipe):
    # An overlay stage can build with DESKTOP_FLAVOR=desktop.
    write_recipe(recipe, "kde")
    assert "user" in write_recipe(recipe, "desktop")
    write_recipe(recipe, "gnome")
    assert "user" not in write_recipe(recipe, "desktop")
