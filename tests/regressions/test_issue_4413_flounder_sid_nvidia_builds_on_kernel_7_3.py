"""tunaOS#4413: flounder-sid *-nvidia failed nightly once sid dropped 7.2.

debian-nvidia-kernel-hold.sh capped nvidia-kernel-dkms 550.163.01-6 at kernel
7.2, and sid no longer carries a linux-image-*-amd64 at or below 7.2, so the
hold script exited 1 (`nvidia-kernel-dkms 550.163.01-6 does not build on
kernel 7.3 (ceiling 7.2)`, runs 44600326466 and 45891826709, all three of
xfce/gnome/kde-nvidia).

The ceiling was unmeasured, not the driver broken. Measured in debian:sid on
2026-12-01: apt-get install nvidia-kernel-dkms 550.163.01-6 against
linux-headers-7.3.6+deb14-amd64 -> `dkms status`:
nvidia-current/550.163.01, 7.3.6+deb14-amd64, x86_64: installed. The ceiling
for 550.163.01-6+ is now 7.3.

Falsification: behavioural. On the unfixed script the first two tests fail
(ceiling 7.2, no archive kernel at or below it, exit 1). The second and
third also hold what must NOT change: a kernel above the new measured
ceiling is still held back to one at or below it, and the build still
fails closed when none remains.

The harness (apt-cache/apt-get stubs on PATH, scratch modules root) is the
one from the #2696 test.
"""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "issue_2696",
    Path(__file__).with_name(
        "test_issue_2696_debian_nvidia_holds_a_kernel_the_driver_builds_on.py"
    ),
)
_M = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_M)
_run = _M._run

# The sid archive as measured on 2026-11-26 (run 45891826709): one kernel.
SID_NOW = ["7.3.6+deb14-amd64"]


def test_driver_550_163_01_6_builds_on_sids_7_3_kernel(tmp_path):
    proc, trees, calls, _ = _run(
        tmp_path, "7.3.6+deb14-amd64", "550.163.01-6", SID_NOW
    )
    assert proc.returncode == 0, proc.stderr
    # No swap: the shipped kernel stays and apt is not asked to change it.
    assert trees == ["7.3.6+deb14-amd64"] and calls == []


def test_a_7_4_kernel_is_held_to_the_measured_7_3_ceiling(tmp_path):
    proc, trees, calls, _ = _run(
        tmp_path,
        "7.4.1+deb14-amd64",
        "550.163.01-6",
        ["7.3.6+deb14-amd64", "7.4.1+deb14-amd64"],
    )
    assert proc.returncode == 0, proc.stderr
    assert trees == ["7.3.6+deb14-amd64"]
    assert any("install" in c and "linux-image-7.3.6+deb14-amd64" in c for c in calls)


def test_a_7_4_kernel_fails_closed_when_no_7_3_kernel_remains(tmp_path):
    proc, trees, calls, _ = _run(
        tmp_path, "7.4.1+deb14-amd64", "550.163.01-6", ["7.4.1+deb14-amd64"]
    )
    assert proc.returncode != 0
    assert trees == ["7.4.1+deb14-amd64"] and calls == []
