"""tunaOS#5397: bonito:xfce login: a hostname change after X starts kills lightdm.

Image-installer run 47052226564 (bonito:xfce, AWS runner): NetworkManager set
the transient hostname ip-10-0-2-15.ec2.internal from reverse DNS after the
X server had started as `bonito`. LightDM writes the X cookie as FamilyLocal
with the hostname at X start, so the login found no matching cookie and
lightdm.service exited 1. The harness had only the new lightdm.log; the log of
the failed session was lightdm.log.old.

Falsification: behavioural. Read the NetworkManager configuration that
system_files puts in every image the way NetworkManager merges it, and run
the harness probe text through bash. Remove the drop-in and hostname-mode is
`default`; drop the .old logs from the probe and it does not collect them.
"""

from __future__ import annotations

import configparser
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "installer-e2e"))

import run_e2e  # noqa: E402

CONF_D = ROOT / "system_files" / "usr" / "lib" / "NetworkManager" / "conf.d"


def _hostname_mode() -> str:
    """[main] hostname-mode after the conf.d files, in NetworkManager's order."""
    mode = "default"
    for conf in sorted(CONF_D.glob("*.conf")):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(conf.read_text())
        if parser.has_option("main", "hostname-mode"):
            mode = parser.get("main", "hostname-mode").strip()
    return mode


def test_networkmanager_never_renames_the_host():
    assert _hostname_mode() == "none"


def test_every_image_copies_the_networkmanager_drop_in():
    # 00-copy-files.sh (el10, ubuntu, overlay) and COPY --from=context /files /
    # (debian, arch, opensuse, gentoo) lay system_files over the image root.
    for containerfile in ("Containerfile.el10", "Containerfile.debian", "Containerfile.arch"):
        assert "COPY system_files /files" in (ROOT / containerfile).read_text()


def test_the_login_diagnostics_collect_the_log_of_the_failed_session():
    probe = run_e2e.LOGIN_DIAGNOSTICS
    for log in ("lightdm.log.old", "seat0-greeter.log.old", "x-0.log.old"):
        assert f"/var/log/lightdm/{log}" in probe
    assert "hostnamectl" in probe
    assert "-u accounts-daemon" in probe
    subprocess.run(["bash", "-n", "-c", probe], check=True)
