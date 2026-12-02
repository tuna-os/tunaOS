"""tunaOS#5284: a BuildStream composefs cell must give bootc a layer it can import.

The tromso:kde medium failed at `bootc install to-disk --composefs-backend`
with "Setting up composefs boot: Unexpected EOF in splitstream" (run
46703632252, job 142843849577). The five layers that the BuildStream
oci-builder wrote in ghcr.io/tuna-os/tromso:latest have no tar end-of-archive
marker, and the composefs importer stops on such a layer. The live image of a
composefs cell from a `[[sibling_images]]` repo is now built with
`podman build --squash-all`, so podman writes it as one complete layer. Other
cells keep their layers.

The same build ran dracut in an image that keeps glibc in
/usr/lib/x86_64-linux-gnu. dracut-install does not search that directory, so
it logged "could not locate dependency libc.so.6" for systemd and bash, and
the initramfs had no libc. The check passed anyway because it looked only for
two units. The dracut step now gives dracut the loader's libc directory, and
it fails when the initramfs has no libc.so.6.

Falsification: behavioural for the squash. The test runs the real
build-live-image.sh with a podman stub on PATH and reads the arguments it
received. Drop SQUASH from the podman command (or the sibling test in the
resolver) and the tromso:kde and brussels:xfce cases fail. Squash every cell
and the grouper:gnome and albacore:gnome cases fail. Structural for the dracut
step. Revert the Containerfile.live change and the order and libc checks fail.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MEDIUM = ROOT / "installer-medium"
CONTAINERFILE = MEDIUM / "Containerfile.live"


def _podman_args(cell: str, tmp_path: Path) -> list[str]:
    log = tmp_path / "podman.args"
    stub = tmp_path / "bin" / "podman"
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >>"{log}"\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, PATH=f"{stub.parent}:{os.environ['PATH']}")
    subprocess.run(
        ["bash", str(MEDIUM / "build-live-image.sh"), cell],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    return log.read_text().splitlines()


@pytest.mark.parametrize("cell", ["tromso:kde", "brussels:xfce"])
def test_buildstream_composefs_cell_is_squashed(cell: str, tmp_path: Path) -> None:
    args = _podman_args(cell, tmp_path)
    assert args[0] == "build"
    assert "--squash-all" in args, f"{cell}: podman build {args}"


@pytest.mark.parametrize("cell", ["grouper:gnome", "albacore:gnome"])
def test_other_cells_keep_their_layers(cell: str, tmp_path: Path) -> None:
    args = _podman_args(cell, tmp_path)
    assert args[0] == "build"
    assert "--squash-all" not in args, f"{cell}: podman build {args}"


def _dracut_run() -> str:
    text = CONTAINERFILE.read_text()
    for block in re.split(r"\n(?=RUN )", text):
        if "dracut --force" in block:
            return block
    raise AssertionError("Containerfile.live has no dracut RUN step")


def test_dracut_sees_the_loader_libc_directory() -> None:
    run = _dracut_run()
    conf = run.find("/etc/ld.so.conf.d/zz-medium-dracut.conf")
    assert conf != -1, "dracut runs with no ld.so.conf.d entry for the loader's libc directory"
    assert conf < run.find("dracut --force"), "the ld.so.conf.d entry must exist before dracut runs"
    assert "rm -f /etc/ld.so.conf.d/zz-medium-dracut.conf" in run, "the dracut-only entry must not ship"


def test_initramfs_without_libc_fails_the_step() -> None:
    run = _dracut_run()
    assert r"grep -q 'libc\.so\.6' /tmp/medium-initrd.list" in run, (
        "the step must fail when the rebuilt initramfs has no libc.so.6"
    )


def test_libc_lookup_names_a_directory_with_libc() -> None:
    """The lookup the step uses gives a real directory on a glibc host."""
    out = subprocess.run(
        ["sh", "-c", "ldd /bin/sh | awk '$1 == \"libc.so.6\" { print $3 }'"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not out:
        pytest.skip("host /bin/sh is not linked against glibc")
    assert (Path(os.path.realpath(out)).parent / "libc.so.6").exists()
