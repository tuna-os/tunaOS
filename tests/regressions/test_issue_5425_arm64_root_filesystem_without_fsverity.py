"""tunaOS#5425: the arm64 marlin image does not install on a verity ext4 root.

All six published arm64 images failed the boot probe (run 51493718372). In the
xfce and cosmic serial logs bootc-root-setup.service stops with `Opening ref
'images/<digest>'` and `Operation not supported (os error 95)`. Arch Linux ARM
builds linux-aarch64 without CONFIG_FS_VERITY, and such a kernel refuses to
open a file that has the ext4 verity flag. bootc sets that flag on an ext4 or
btrfs root and not on xfs, so the arm64 image must default to xfs. amd64 keeps
ext4.

Falsification: behavioural. The test runs the Containerfile's own RUN step on a
copy of the marlin install config. Without the aarch64 branch the config keeps
ext4, and test_arm64_defaults_to_a_root_without_fsverity fails.
"""

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONFIG = "/usr/lib/bootc/install/50-marlin.toml"

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="the step runs jq")

# bootc prints its merged [install] table as JSON.
BOOTC = """#!/usr/bin/env python3
import json, sys, tomllib
assert sys.argv[1:] == ["install", "print-configuration"]
print(json.dumps(tomllib.load(open({config!r}, "rb"))["install"]))
"""


def install_step() -> str:
    """The one RUN step that checks the install configuration, as shell."""
    lines = (ROOT / "Containerfile.arch").read_text().replace("\\\n", " ").splitlines()
    steps = [line for line in lines if re.match(r"RUN\b.*bootc install print-configuration", line)]
    assert len(steps) == 1
    return steps[0].removeprefix("RUN ")


def run_step(tmp_path: Path, machine: str, text: str | None = None):
    config = tmp_path / "50-marlin.toml"
    config.write_text(text or (ROOT / "system_files_overrides/marlin" / CONFIG.lstrip("/")).read_text())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("uname", f"#!/bin/sh\necho {machine}\n"), ("bootc", BOOTC.format(config=str(config)))):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    script = f'PATH="{bin_dir}:$PATH"; ' + install_step().replace(CONFIG, str(config))
    proc = subprocess.run(["sh", "-c", script], text=True, capture_output=True)
    return proc, tomllib.loads(config.read_text())["install"]


def test_arm64_defaults_to_a_root_without_fsverity(tmp_path):
    proc, install = run_step(tmp_path, "aarch64")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert install["filesystem"]["root"]["type"] == "xfs"
    assert install["bootloader"] == "systemd"


def test_amd64_keeps_ext4(tmp_path):
    proc, install = run_step(tmp_path, "x86_64")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert install["filesystem"]["root"]["type"] == "ext4"


@pytest.mark.parametrize("machine", ["aarch64", "x86_64"])
def test_another_root_filesystem_stops_the_build(tmp_path, machine):
    text = '[install]\nbootloader = "systemd"\n[install.filesystem.root]\ntype = "btrfs"\n'
    proc, _ = run_step(tmp_path, machine, text)
    assert proc.returncode != 0
