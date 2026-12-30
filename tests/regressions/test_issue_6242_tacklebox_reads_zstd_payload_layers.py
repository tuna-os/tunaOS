"""tunaOS#6242: every tacklebox selection can verify zstd payload layers.

At d5324fb the offline payload check copied to a Docker-format destination,
which refuses zstd layers, so the yellowfin:kde arm64 ISO failed
(run 51783878595). tacklebox#625 (a75ec16) fixes it.

A source build selects its commit from image-versions.yaml. The adapter used to
read that file from the working directory and fall back to the literal 3b45982,
which predates the fix.

Falsification: behavioural for the source build. Restore the working-directory
read and the 3b45982 fallback and the adapter leaves the pin; drop the `|| true`
on the pin lookup and `errexit` ends a strict shell with no error. Structural for
the pin: set it back to d5324fb and the pin test goes red.
"""

from __future__ import annotations

import os
import runpy
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]

OLDER_PINS = runpy.run_path(
    str(Path(__file__).with_name("test_issue_6107_tacklebox_verifies_the_offline_store.py"))
)["PINS_THAT_PACK_UNCHECKED_LAYERS"]
PINS_THAT_REFUSE_ZSTD_LAYERS = OLDER_PINS | {"d5324fb8908b28a51788c0c8043a835f10ef0e45"}


def _pin() -> str:
    return yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]


def test_tacklebox_pin_reads_zstd_layers() -> None:
    assert _pin() not in PINS_THAT_REFUSE_ZSTD_LAYERS


def test_source_build_selects_the_pin_from_any_directory(tmp_path: Path) -> None:
    """A cached binary of the pinned commit is used as is, with no fetch."""
    cache = tmp_path / "cache"
    cache.mkdir()
    fake = cache / "tacklebox"
    fake.write_text(f'#!/bin/sh\n[ "$1" = version ] && echo "tacklebox {_pin()}"\nexit 0\n')
    fake.chmod(0o755)
    # A selection of any other commit reaches git: fail there, offline.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("git", "sleep"):
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\nexit {1 if name == 'git' else 0}\n")
        stub.chmod(0o755)
    (tmp_path / "recipe.json").write_text("{}\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TACKLEBOX_", "TBOX_"))}
    env |= {
        "PATH": f"{bin_dir}:{env['PATH']}",
        "TACKLEBOX_FROM_SOURCE": "1",
        "TACKLEBOX_CACHE": str(cache),
    }
    result = subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; tunaos_run_tacklebox recipe.json . test.iso',
            "_",
            str(ROOT / "scripts/lib/tacklebox.sh"),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "Building tacklebox" not in result.stderr


@pytest.mark.parametrize("versions", ["downloads: {}\n", None], ids=["no-entry", "no-file"])
def test_source_build_without_a_pin_says_why(tmp_path: Path, versions: str | None) -> None:
    """The ISO scripts run under strict mode, where a failed grep ends the shell."""
    lib = tmp_path / "scripts/lib/tacklebox.sh"
    lib.parent.mkdir(parents=True)
    shutil.copy(ROOT / "scripts/lib/tacklebox.sh", lib)
    if versions is not None:
        (tmp_path / "image-versions.yaml").write_text(versions)
    (tmp_path / "recipe.json").write_text("{}\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TACKLEBOX_", "TBOX_"))}
    env |= {"TACKLEBOX_FROM_SOURCE": "1", "TACKLEBOX_CACHE": str(tmp_path / "cache")}
    result = subprocess.run(
        [
            "bash",
            "-c",
            'set -euo pipefail; source "$1"; tunaos_run_tacklebox recipe.json . test.iso',
            "_",
            str(lib),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "no tacklebox pin" in result.stderr
