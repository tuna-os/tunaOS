"""Pantheon: LightDM starts after accounts-daemon (#5977).

image-installer run 50838111534: after `bootc switch` and after the rollback,
the greeter showed two identical cards for one uid 1000 account.
"""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build_scripts" / "desktop" / "pantheon-lightdm-ordering.sh"
DROPIN = "usr/lib/systemd/system/lightdm.service.d/50-tunaos-accounts.conf"


def run(root):
    return subprocess.run([str(SCRIPT)], env={**os.environ, "TUNAOS_DM_ROOT": str(root)},
                          capture_output=True, text=True, check=True)


def files(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def test_dropin_orders_lightdm_after_accounts_daemon_and_is_idempotent(tmp_path):
    run(tmp_path)
    first = (tmp_path / DROPIN).read_text()
    run(tmp_path)
    assert (tmp_path / DROPIN).read_text() == first
    assert re.search(r"^\[Unit\]$", first, re.M)
    assert re.search(r"^After=accounts-daemon\.service$", first, re.M)
    assert re.search(r"^Wants=accounts-daemon\.service$", first, re.M)
    assert files(tmp_path) == [DROPIN]


def test_both_pantheon_paths_call_the_script():
    session = (ROOT / "build_scripts/desktop/pantheon-session-setup.sh").read_text()
    # A child process with no arguments: install-desktop.sh sources after_install with its own "$1".
    assert re.search(r'^bash "[^"]*/pantheon-lightdm-ordering\.sh"$', session, re.M)
    runtime = (ROOT / "build_scripts/desktop/configure-desktop-runtime.sh").read_text()
    assert re.search(r"^\s*/run/context/build_scripts/desktop/pantheon-lightdm-ordering\.sh$", runtime, re.M)
    assert os.access(SCRIPT, os.X_OK)
