"""The `virgl` dispatch input of luks-e2e.yml (#6326).

niri does not draw on plain virtio-vga, so its cell fails the pixel gate on a
hosted runner. The opt-in gives QEMU a vgem render node, and must keep the
pixel gate fatal.
"""

import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/luks-e2e.yml").read_text())
STEPS = {s.get("name"): s for s in WORKFLOW["jobs"]["luks"]["steps"]}


def test_dispatch_input_is_an_opt_in():
    spec = WORKFLOW.get("on", WORKFLOW.get(True))["workflow_dispatch"]["inputs"]["virgl"]
    assert spec["type"] == "boolean"
    assert spec["default"] is False
    assert STEPS["Prepare the hosted virgl display"]["if"] == "inputs.virgl"


@pytest.mark.parametrize("value", ["1", ""])
def test_harness_environment(tmp_path, value):
    """Run the lines of the e2e step that build the harness environment."""
    run = STEPS["LUKS install + unlock verification"]["run"]
    block = re.search(r"^gpu=\(\)\n.*?^fi$", run, re.MULTILINE | re.DOTALL).group(0)
    sudo = tmp_path / "sudo"
    sudo.write_text("#!/bin/sh\n")
    sudo.chmod(0o755)
    out = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", block + '\nprintf "%s\\n" "${gpu[@]}"'],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "TUNAOS_E2E_VIRGL": value},
    ).stdout.split()
    expected = [
        "TBOX_E2E_GPU=virgl",
        "TUNAOS_PIXEL_GATE_VIRGL=require",
        "TBOX_E2E_OVMF_RAM=/usr/share/ovmf/OVMF.fd",
    ]
    assert out == (expected if value else [])
    assert 'env "${gpu[@]}"' in run


@pytest.mark.parametrize(
    "ram,expected",
    [
        ("/ovmf.fd", ["-bios", "/ovmf.fd"]),
        (
            "",
            [
                "-drive",
                "if=pflash,format=raw,readonly=on,file=/code.fd",
                "-drive",
                "if=pflash,format=raw,file=/vars.fd",
            ],
        ),
    ],
)
def test_harness_firmware(ram, expected):
    script = (ROOT / "scripts/iso-e2e.sh").read_text()
    block = re.search(r"^FIRMWARE_ARGS=\(\n.*?^fi$", script, re.MULTILINE | re.DOTALL)
    assert block, "iso-e2e.sh has no FIRMWARE_ARGS"
    out = subprocess.run(
        [
            "bash",
            "-euo",
            "pipefail",
            "-c",
            block.group(0) + '\nprintf "%s\\n" "${FIRMWARE_ARGS[@]}"',
        ],
        check=True,
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "UEFI_CODE": "/code.fd",
            "OVMF_VARS": "/vars.fd",
            "TBOX_E2E_OVMF_RAM": ram,
        },
    ).stdout.split()
    assert out == expected
    # Every VM of a run boots the same firmware.
    assert script.count("if=pflash") == 2
    assert script.count('"${FIRMWARE_ARGS[@]}"') >= 6
