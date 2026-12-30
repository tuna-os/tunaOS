"""tunaOS#6008: the first boot of a Snapper image can make an account.

In the published 20261210 image (QEMU, 2026-12-22) the keyboard page of the
wizard never finished: org.freedesktop.locale1.read-only.conf denied
SetX11Keyboard. The base has no such file; payload.sh put it back with the
systemd package. The network page then stopped the wizard, because the image
had no NetworkManager. The screen showed nothing for the 577 seconds before
that.

The tests hold: the policy file is removed after the payload is copied in; the
network-manager snap is in the seed and snapd lets the session talk to it; a
system without the snap keeps networkd; and the first start prints its
progress, while a later start prints nothing.

Falsification: behavioural for the policy, the seed list, the snapd patch
list and the progress script, which run the real code: remove the `rm`, the
`--snap network-manager` line or the glob in build_snapd, and the matching
test fails. Structural for the renderer unit: drop a condition and
test_an_updated_system_without_the_snap_keeps_networkd fails.
"""

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()
BOOTCIFY = (ROOT / "snapper/bootcify.sh").read_text()
ROOTFS = ROOT / "snapper/rootfs/usr"
POLICY = "usr/share/dbus-1/system.d/org.freedesktop.locale1.read-only.conf"


def function(name):
    return re.search(rf"^{name}\(\) \{{\n.*?^\}}$", CI, re.MULTILINE | re.DOTALL).group(0)


def test_the_locale1_read_only_policy_is_removed(tmp_path):
    policy = tmp_path / POLICY
    policy.parent.mkdir(parents=True)
    policy.write_text("<busconfig/>\n")
    keep = policy.with_name("org.freedesktop.locale1.conf")
    keep.write_text("<busconfig/>\n")
    start = BOOTCIFY.index("# ── Keyboard page")
    section = BOOTCIFY[start : BOOTCIFY.index("\n# ── ", start + 1)]
    subprocess.run(["sh", "-eu", "-c", section.replace(" /usr/", f" {tmp_path}/usr/")], check=True)
    assert not policy.exists() and keep.exists()


def test_the_seed_has_the_network_manager_snap():
    body = function("seed_overlay")
    lines = [line for line in body.splitlines() if not line.lstrip().startswith("#")]
    assert any("snaps+=(--snap network-manager=" in line for line in lines)
    assert body.index("--snap network-manager=") < body.index("snap prepare-image")


def test_every_snapd_patch_is_applied(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "git.log"
    (bindir / "git").write_text(f'#!/bin/sh\necho "$@" >>{log}\nmkdir -p {tmp_path}/work/snapd-src\n')
    (bindir / "go").write_text(f"#!/bin/sh\n: >{tmp_path}/work/snapd-classic\n")
    for tool in bindir.iterdir():
        tool.chmod(0o755)
    script = f'set -eu\nW={tmp_path}/work; HERE={ROOT}/snapper\nSNAPD_FORK=x SNAPD_FORK_SHA=y\n{function("build_snapd")}\nbuild_snapd'
    subprocess.run(
        ["bash", "-c", script],
        check=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
    )
    (applied,) = [line for line in log.read_text().splitlines() if " apply " in line]
    for patch in (ROOT / "snapper/snapd").glob("*.patch"):
        assert str(patch) in applied
    assert "network-manager" in applied


def test_an_updated_system_without_the_snap_keeps_networkd():
    unit = (ROOTFS / "lib/systemd/system/snapper-network-renderer.service").read_text()
    conditions = set(re.findall(r"^ConditionPathExistsGlob=(.*)$", unit, re.MULTILINE))
    assert conditions == {
        "!/var/lib/snapd/snaps/network-manager_*.snap",
        "!/var/lib/snapd/seed/snaps/network-manager_*.snap",
    }
    assert "netplan-configure.service" in re.search(r"^Before=(.*)$", unit, re.MULTILINE).group(1)
    assert "sysinit.target.wants/snapper-network-renderer.service" in BOOTCIFY


CHANGES = """ID   Status  Spawn  Ready  Summary
1    Done    today  today  Change configuration of "core" snap
2    Doing   today  -      Initialize system state
"""
CHANGE = """Status  Spawn  Ready  Summary
Done    today  today  Ensure prerequisites for "snapd" are available
Doing   today  -      Mount snap "core26" (848)
Do      today  -      Make snap "core26" (848) available to the system
Do      today  -      Mark system seeded

......................................................................
Mount snap "core26" (848)

Done    not a task
"""


def run_first_start(tmp_path, seeded):
    """The real script; the display manager is up at the third look."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (tmp_path / "changes").write_text(CHANGES)
    (tmp_path / "change").write_text(CHANGE)
    (bindir / "snap").write_text(
        f'#!/bin/sh\ncase "$1" in\nget) echo {seeded} ;;\nchanges) cat {tmp_path}/changes ;;\n'
        f'change) [ "$2" = 2 ] && cat {tmp_path}/change ;;\nesac\n'
    )
    (bindir / "systemctl").write_text(f"#!/bin/sh\necho x >>{tmp_path}/n\n[ $(wc -l <{tmp_path}/n) -ge 3 ]\n")
    for tool in bindir.iterdir():
        tool.chmod(0o755)
    return subprocess.run(
        ["sh", str(ROOTFS / "libexec/snapper-first-start")],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "SNAPPER_PROGRESS_INTERVAL": "0"},
    ).stdout


def test_the_first_start_shows_its_progress(tmp_path):
    out = run_first_start(tmp_path, "false")
    assert out.count("25%") == 2 and "step 1 of 4" in out


def test_a_later_start_prints_nothing(tmp_path):
    assert run_first_start(tmp_path, "true") == ""
