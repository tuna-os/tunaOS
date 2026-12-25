"""The `allow_btrfs` dispatch input must reach the disk the E2E installs (#4906).

The btrfs probe runs while the live ISO is built, and iso-e2e.sh writes its own
fisherman recipe. A workflow that only exports TUNAOS_INSTALLER_ALLOW_BTRFS to
the E2E step installs xfs and reports a green "btrfs" cell.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
VAR = "TUNAOS_INSTALLER_ALLOW_BTRFS"
EXPR = "${{ inputs.allow_btrfs && '1' || '0' }}"


def workflow(name):
    data = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    return data, data.get("on", data.get(True))


def step(data, job, name):
    return next(s for s in data["jobs"][job]["steps"] if s.get("name") == name)


@pytest.mark.parametrize("name", ["iso-e2e.yml", "luks-e2e.yml"])
def test_dispatch_input_is_an_opt_in(name):
    _, on = workflow(name)
    spec = on["workflow_dispatch"]["inputs"]["allow_btrfs"]
    assert spec["type"] == "boolean"
    assert spec["default"] is False


@pytest.mark.parametrize(
    "name,job,step_name",
    [
        ("iso-e2e.yml", "e2e", "Build the ISO on this runner"),
        ("luks-e2e.yml", "luks", "Build dev ISO"),
        ("luks-e2e.yml", "luks", "LUKS install + unlock verification"),
    ],
)
def test_steps_receive_the_opt_in(name, job, step_name):
    data, _ = workflow(name)
    assert step(data, job, step_name)["env"][VAR] == EXPR


def test_opt_in_survives_sudo():
    data, _ = workflow("luks-e2e.yml")
    build = step(data, "luks", "Build dev ISO")["run"]
    assert VAR in re.search(r"--preserve-env=(\S+)", build).group(1).split(",")
    install = step(data, "luks", "LUKS install + unlock verification")["run"]
    assert f'{VAR}="${VAR}"' in install


@pytest.mark.parametrize("value,exported", [("1", "1"), ("0", "unset")])
def test_iso_build_hands_the_opt_in_to_the_live_customize(tmp_path, value, exported):
    """Run the wrapper generator of build-iso-tacklebox.sh, then the wrapper."""
    script = (ROOT / "scripts/build-iso-tacklebox.sh").read_text()
    block = re.search(
        r"^\{\n\techo '#!/usr/bin/env bash'\n.*?^\} >[^\n]*$", script, re.M | re.S
    ).group(0)
    (tmp_path / "customize-live-real.sh").write_text(f'echo "${{{VAR}:-unset}}"\n')
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", block],
        check=True,
        env={
            "PATH": "/usr/bin:/bin",
            VAR: value,
            "CUSTOMIZE_DIR": str(tmp_path),
            "IMAGE_REF": "i",
            "BASE_DIGEST": "d",
            "SOURCE_PLATFORM": "p",
            "PAYLOAD_REF": "r",
            "LIVE_ROUTE": "",
        },
    )
    out = subprocess.run(
        ["bash", str(tmp_path / "customize-live.sh")],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin"},
    )
    assert out.stdout.strip() == exported


def live_recipe_filesystem(recipe_fs, probed_fs):
    """Run the harness function against a stub guest."""
    script = (ROOT / "scripts/iso-e2e.sh").read_text()
    func = re.search(r"^live_recipe_filesystem\(\) \{\n.*?^\}$", script, re.M | re.S)
    assert func, "iso-e2e.sh has no live_recipe_filesystem()"
    recipe = json.dumps({"filesystem": recipe_fs} if recipe_fs else {})
    stub = f"""
set -euo pipefail
SCRIPT_DIR=/nonexistent GUEST_HOME=/home/liveuser GUEST_SCP_DEST=guest
_ssh() {{
    case "$*" in
    *recipe.json*) echo '{recipe}' ;;
    *{VAR}=1*installer-recipe-backend.sh*) printf 'bootloader=grub2\\nfilesystem={probed_fs}\\n' ;;
    *) return 1 ;;
    esac
}}
ssh_cmd=(_ssh)
scp_cmd=(true)
{func.group(0)}
live_recipe_filesystem
"""
    return subprocess.run(["bash", "-c", stub], capture_output=True, text=True)


@pytest.mark.parametrize("fs", ["btrfs", "ext4", "xfs"])
def test_harness_installs_what_the_live_recipe_carries(fs):
    result = live_recipe_filesystem(fs, fs)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == fs


@pytest.mark.parametrize("recipe_fs,probed_fs", [("xfs", "btrfs"), ("", "btrfs")])
def test_harness_fails_when_the_opt_in_did_not_reach_the_iso(recipe_fs, probed_fs):
    assert live_recipe_filesystem(recipe_fs, probed_fs).returncode != 0
