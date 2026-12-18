"""tunaOS#5661: snapper:gnome booted into Ubuntu's "Welcome to Ubuntu" wizard.

The installed system had no account, so its first boot ran ubuntu-desktop-init
(image-installer run 48599498654). Maintainer decision: the installer makes the
account on a Snapper medium. The test runs the real fe_install_gnome_setup
against a fake payload and reads the pages.conf it installs: with
/usr/share/snapper present the live flow has the user page before the
installer page; any other medium keeps the flow without it.

Falsification: behavioral. Make install-gnome-setup.sh always install pages.conf
and test_snapper_medium_has_the_user_page_before_the_installer fails; always
install pages-snapper.conf and test_other_media_keep_the_flow_without_the_user_page
fails.
"""
import configparser
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FE = ROOT / "installer-medium" / "frontends"


def installed_flow(tmp_path, snapper):
    payload = tmp_path / "payload" / "gnome-setup" / "usr" / "bin"
    payload.mkdir(parents=True)
    (payload / "gnome-setup").write_text("#!/bin/sh\n")
    (payload / "gnome-setup").chmod(0o755)
    root = tmp_path / "root"
    (root / "usr/share/medium-live/payload.d").mkdir(parents=True)
    if snapper:
        (root / "usr/share/snapper").mkdir(parents=True)
    script = (
        f'set -euo pipefail; export MEDIUM_FRONTENDS={FE} MEDIUM_PAYLOAD={tmp_path/"payload"}; '
        f'source {FE}/lib.sh; source {FE}/gnome/install-gnome-setup.sh; '
        f'fe_init {root} gnome; fe_install_gnome_setup'
    )
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    cp = configparser.RawConfigParser(strict=False)
    cp.read(root / "usr/lib/gnome-setup/pages.conf")
    return cp["modes"]["live-initial-setup"].split(";")


def test_snapper_medium_has_the_user_page_before_the_installer(tmp_path):
    flow = installed_flow(tmp_path, snapper=True)
    assert "user" in flow
    assert flow.index("user") < flow.index("installer")


def test_other_media_keep_the_flow_without_the_user_page(tmp_path):
    assert "user" not in installed_flow(tmp_path, snapper=False)
