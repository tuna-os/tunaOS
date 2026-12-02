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

With libc in place, the live boot of the proof run (46812272880) stopped at
switch-root: "/sysroot does not seem to be an OS tree". bootc's dracut module
is opt-in, and tromso does not opt in, so the initramfs had no
bootc-root-setup.service to mount the composefs deployment. The step now adds
the module when the image ships it, and checks that the unit is inside.
tromso's published image has no bootc-root-setup.service (only the
initramfs-setup binary), so the module put no unit in the initramfs (run
46837591854). The step installs a copy of bootc's unit when the image has
none, and the check matches the unit's own path, not its drop-in directory.
With the unit inside, systemd still never started it (run 46854600406): the
module's link into initrd-root-fs.target did not take effect. A drop-in of
the medium makes that target want the unit.

Falsification: behavioural for the squash. The test runs the real
build-live-image.sh with a podman stub on PATH and reads the arguments it
received. Drop SQUASH from the podman command (or the sibling test in the
resolver) and the tromso:kde and brussels:xfce cases fail. Squash every cell
and the grouper:gnome and albacore:gnome cases fail. Structural for the dracut
step. Revert the Containerfile.live change and the order, libc, bootc module
bootc unit and target drop-in checks fail.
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
    assert out, "ldd /bin/sh names no libc.so.6"
    assert (Path(os.path.realpath(out)).parent / "libc.so.6").exists()


def test_bootc_module_joins_the_rebuild_when_the_image_ships_it() -> None:
    run = _dracut_run()
    assert re.search(r"modules\.d/\[0-9\]\[0-9\]bootc", run), "the step must look for the bootc dracut module"
    assert re.search(r"dracut --force[^;]*\$\{add\}", run), "dracut must get --add bootc when the module exists"
    # The unit path itself: 'bootc-root-setup.service' alone also matches the
    # medium's drop-in directory, bootc-root-setup.service.d/.
    assert "grep -qE 'usr/lib/systemd/system/bootc-root-setup\\.service$' /tmp/medium-initrd.list" in run, (
        "the step must fail when the bootc module was added and its unit is not in the initramfs"
    )
    assert "grep -q 'usr/lib/bootc/initramfs-setup' /tmp/medium-initrd.list" in run


def test_an_image_without_the_bootc_unit_gets_a_copy() -> None:
    run = _dracut_run()
    install = run.find("/usr/share/medium-live/bootc-root-setup.service")
    assert install != -1, "an image with the bootc module and no unit must get the unit"
    assert install < run.find("dracut --force")
    assert "[ ! -e /usr/lib/systemd/system/bootc-root-setup.service ]" in run, "an image's own unit wins"
    unit = (MEDIUM / "live/usr/share/medium-live/bootc-root-setup.service").read_text()
    assert "ExecStart=/usr/lib/bootc/initramfs-setup setup-root" in unit
    assert re.search(r"^ConditionKernelCommandLine=\|?composefs$", unit, re.M), "it must run only on a composefs boot"


def test_initrd_root_fs_target_wants_the_bootc_unit() -> None:
    import configparser

    dropin = MEDIUM / "live/usr/lib/systemd/system/initrd-root-fs.target.d/10-medium-bootc.conf"
    cfg = configparser.ConfigParser(strict=False)
    cfg.read_string(dropin.read_text())
    assert "bootc-root-setup.service" in cfg["Unit"]["Wants"].split()
    conf = (MEDIUM / "live/usr/lib/dracut/dracut.conf.d/60-medium-live.conf").read_text()
    assert "/usr/lib/systemd/system/initrd-root-fs.target.d/10-medium-bootc.conf" in conf, (
        "dracut must put the drop-in in the initramfs"
    )
    assert "grep -q 'initrd-root-fs.target.d/10-medium-bootc.conf' /tmp/medium-initrd.list" in _dracut_run()
