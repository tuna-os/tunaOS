"""tunaOS#6007: the Snapper image configures its network interfaces.

The core26-desktop base of 2026-12-11 and later ships
/etc/netplan/00-default-nm-renderer.yaml (`renderer: NetworkManager`), for
images that carry the network-manager snap. Snapper seeded no such snap, so
netplan wrote no networkd configuration and no service took the interface:
no DNS and no SSH on all five desktops that got as far as the VM (run
50970512346, serial.log and serial-n.log; 20261210, built before that change,
got an address on both boots).

The second test holds the directory that snapd's saved `homedirs` setting
names, without which each `snap set system` fails from the second boot on.

Falsification: behavioural for the renderer: the test runs bootcify.sh's own
section on a base with that file; remove the `rm` and the first case fails,
make it unconditional and the second fails. Structural for the directory:
drop the /run/gdm3/home line from the tmpfiles entry and the last test fails.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BOOTCIFY = ROOT / "snapper/bootcify.sh"
TMPFILES = ROOT / "snapper/rootfs/usr/lib/tmpfiles.d/snapper.conf"

RENDERER = "network:\n  renderer: NetworkManager\n"
DHCP = 'network:\n  version: 2\n  ethernets:\n    all-en:\n      match:\n        name: "en*"\n      dhcp4: true\n'


def run_section(root):
    text = BOOTCIFY.read_text()
    section = text[text.index("# ── Network renderer") : text.index("# ── /var-backed directories")]
    code = "\n".join(line for line in section.splitlines() if not line.startswith("#"))
    code = code.replace("/etc/netplan", f"{root}/etc/netplan").replace("/var/lib/snapd", f"{root}/var/lib/snapd")
    subprocess.run(["sh", "-eu", "-c", code], check=True, capture_output=True)


@pytest.mark.parametrize("with_snap", [False, True], ids=["no-snap", "network-manager-snap"])
def test_the_renderer_is_one_the_image_has(tmp_path, with_snap):
    netplan = tmp_path / "etc/netplan"
    netplan.mkdir(parents=True)
    (netplan / "00-default-nm-renderer.yaml").write_text(RENDERER)
    (netplan / "00-snapd-config.yaml").write_text(DHCP)
    seed = tmp_path / "var/lib/snapd/seed/snaps"
    seed.mkdir(parents=True)
    (seed / "provd_x1.snap").touch()
    if with_snap:
        (seed / "network-manager_1074.snap").touch()
    run_section(tmp_path)
    left = "".join(p.read_text() for p in netplan.iterdir())
    assert ("NetworkManager" in left) is with_snap
    assert "dhcp4: true" in left


def test_the_homedirs_directory_exists_before_snapd():
    dirs = [line.split()[1] for line in TMPFILES.read_text().splitlines() if line.startswith("d ")]
    assert "/run/gdm3/home" in dirs
