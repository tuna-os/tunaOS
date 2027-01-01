"""live-seed-tools.sh: the tools of a btrfs seed medium (tunaOS#6497)."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "installer-medium/live-seed-tools.sh"


def run(tmp, seed, backend, present=(), brings=()):
    """Run with a PATH that has only `present` and a pacman that installs `brings`."""
    tools = tmp / "bin"
    tools.mkdir()
    (tools / "pacman").write_text(
        f'#!/bin/sh\necho "$*" >>"{tmp}/calls"\nfor t in {" ".join(brings)}; do cp /bin/true "{tools}/$t"; done\n'
    )
    (tools / "pacman").chmod(0o755)
    for name in ("cp",):
        (tools / name).symlink_to(f"/bin/{name}")
    for name in present:
        (tools / name).symlink_to("/bin/true")
    done = subprocess.run(
        ["/bin/bash", str(SCRIPT), seed, backend], env={"PATH": str(tools)}, capture_output=True, text=True, check=False
    )
    log = tmp / "calls"
    return done, log.read_text() if log.exists() else ""


def test_every_other_medium_is_left_alone(tmp_path):
    done, calls = run(tmp_path, "0", "composefs")
    assert done.returncode == 0 and calls == "" and done.stdout == ""


@pytest.mark.parametrize("backend, tools", [("ostree", ["btrfs", "mkfs.btrfs"]), ("composefs", ["btrfs", "mkfs.btrfs", "fsverity"])])
def test_a_seed_gets_only_what_is_missing(tmp_path, backend, tools):
    done, calls = run(tmp_path, "1", backend, brings=tools)
    assert done.returncode == 0, done.stderr
    assert "btrfs-progs" in calls and ("fsverity-utils" in calls) is (backend == "composefs")


def test_an_image_with_the_tools_installs_nothing(tmp_path):
    done, calls = run(tmp_path, "1", "composefs", present=["btrfs", "mkfs.btrfs", "fsverity"])
    assert done.returncode == 0 and calls == ""


def test_a_tool_that_stays_absent_stops_the_build(tmp_path):
    done, _ = run(tmp_path, "1", "composefs", brings=["btrfs", "mkfs.btrfs"])
    assert done.returncode == 1 and "fsverity" in done.stderr
