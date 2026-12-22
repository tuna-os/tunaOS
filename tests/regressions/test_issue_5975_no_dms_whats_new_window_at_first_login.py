"""tunaOS#5975: DMS's "What's New" window covered the first niri desktop.

wolffish:niri, image-installer run 50838111534: "What's New — dms 2.1" opened
over the live installer (usb-1-live-boot.png) and over the first desktop
(usb-5-login.png). DMS skips that window on a first launch only; the
.firstlaunch marker in /etc/skel, which suppresses the welcome window, says it
is not one. DMS also accepts .changelog-<major.minor> for its release line.

Falsification: behavioural. The real hook and check run against a fake image
whose `dms version` prints what the published images print (wolffish:niri
"dms v2.1.2", bonito:niri "dms (git) v2.2-5635"). Without the marker, or after
a DMS update with an old marker, the check fails.
"""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "build_scripts/desktop/niri-system-config.sh"
CHECK = ROOT / "build_scripts/checks/verify-dms-first-login.sh"
DIRS = ("DankMaterialShell", "dms")


def set_dms(root, version_output, code=0):
    dms = root / "usr/bin/dms"
    dms.parent.mkdir(parents=True, exist_ok=True)
    dms.write_text(f'#!/bin/sh\n[ "$1" = version ] || exit 9\necho "{version_output}"\nexit {code}\n')
    dms.chmod(0o755)


def image(tmp_path, version_output="dms v2.1.2", code=0):
    root = tmp_path / "root"
    (root / "usr/share/niri").mkdir(parents=True)
    (root / "usr/share/niri/config.kdl").write_text("binds {\n}\n")
    (root / "usr/lib/systemd/user").mkdir(parents=True)
    (root / "usr/lib/systemd/user/dms.service").write_text("[Unit]\n")
    set_dms(root, version_output, code)
    # Sourced under -e, as install-desktop.sh does.
    subprocess.run(["bash", "-euo", "pipefail", "-c", f'source "{HOOK}"'], check=True,
                   env=os.environ | {"TUNAOS_SYSROOT": str(root)})
    return root


def check(root):
    return subprocess.run([str(CHECK), "--root", str(root)], capture_output=True, text=True, check=False)


@pytest.mark.parametrize("output, release", [
    ("dms v2.1.2", "2.1"), ("dms (git) v2.2-5635", "2.2"), ("dms 2.3.0-beta.1", "2.3"), ("dms v2.10.0", "2.10"),
])
def test_a_new_account_has_the_marker_of_the_installed_dms(tmp_path, output, release):
    root = image(tmp_path, output)
    for name in DIRS:
        assert (root / f"etc/skel/.config/{name}/.changelog-{release}").is_file()
    result = check(root)
    assert result.returncode == 0, result.stdout
    assert f"release={release}" in result.stdout


def test_a_missing_marker_fails(tmp_path):
    """The shipped state: .firstlaunch alone."""
    root = image(tmp_path)
    (root / "etc/skel/.config/dms/.changelog-2.1").unlink()
    assert check(root).returncode == 1


def test_a_marker_of_another_release_fails(tmp_path):
    root = image(tmp_path)
    set_dms(root, "dms v2.2.0")
    assert check(root).returncode == 1


def test_an_unreadable_version_does_not_stop_the_hook_but_fails_the_check(tmp_path):
    root = image(tmp_path, "FATAL", code=1)
    assert (root / "etc/skel/.config/dms/.firstlaunch").is_file()
    assert check(root).returncode == 1


def test_an_image_without_dms_is_skipped(tmp_path):
    result = check(tmp_path)
    assert result.returncode == 0
    assert "SKIP" in result.stdout


@pytest.mark.parametrize("caller", ["install-desktop.sh", "configure-desktop-runtime.sh"])
def test_both_install_paths_run_the_check(caller):
    text = (ROOT / "build_scripts/desktop" / caller).read_text()
    assert "/build_scripts/checks/verify-dms-first-login.sh" in text


def test_dms_is_not_asked_as_root():
    """dms exits with "This program should not be run as root", and image
    builds run as root: without the drop to nobody there is never a version."""
    text = (ROOT / "build_scripts/desktop/dms-release-line.sh").read_text()
    assert 'if [[ "$(id -u)" -eq 0 ]]; then\n\task=(setpriv ' in text
