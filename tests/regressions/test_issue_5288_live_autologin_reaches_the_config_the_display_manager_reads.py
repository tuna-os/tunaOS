"""tunaOS#5288: the live autologin must reach the config the display manager reads.

Image installer run 46703632252: on flounder:kde, flounder:tuna,
flounder-sid:{gnome,kde,tuna}, sailfin:gnome and sailfin:kde, the greeter
stayed on seat0 and the installer never started. medium-live-setup wrote
autologin files that those display managers do not read. The layouts below
are as measured on the published images:

- Debian gdm3 reads /etc/gdm3/daemon.conf, the path compiled into the binary
  (flounder:tuna, flounder-sid:gnome); the setup wrote custom.conf only.
- Debian sddm ships neither /etc/sddm.conf nor /etc/sddm.conf.d (flounder:kde,
  which has Xorg, so kde-sddm-wayland.sh creates no drop-in directory); the
  setup wrote no file.
- openSUSE gdm and sddm read DISPLAYMANAGER_AUTOLOGIN from
  /etc/sysconfig/displaymanager over their own config, and the image ships
  it empty (sailfin:gnome, sailfin:kde).

Falsification: behavioural. Each test runs the real Python block of
medium-live-setup on a scratch root with the measured layout. On the unfixed
script daemon.conf gets no AutomaticLogin, no sddm drop-in is written, and the
sysconfig value stays empty: each test fails.
"""

from __future__ import annotations

import configparser
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SETUP = ROOT / "installer-medium/live/usr/libexec/medium-live-setup"


def run_setup_block(root: Path) -> subprocess.CompletedProcess:
    block = re.search(r"python3 - <<'PY'\n(.*?)\nPY\n", SETUP.read_text(), flags=re.S).group(1)
    return subprocess.run(
        [sys.executable, "-c", block],
        env={**os.environ, "MEDIUM_LIVE_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def autologin_user(conf: Path) -> str | None:
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    config.read(conf)
    if config.get("daemon", "AutomaticLoginEnable", fallback="") != "True":
        return None
    return config.get("daemon", "AutomaticLogin", fallback=None)


def test_debian_gdm3_gets_autologin_in_its_compiled_daemon_conf(tmp_path):
    (tmp_path / "etc/gdm3").mkdir(parents=True)
    (tmp_path / "etc/gdm3/daemon.conf").write_text("[daemon]\nFallbackSession=tuna\n[security]\n")
    (tmp_path / "usr/sbin").mkdir(parents=True)
    # The string the Debian binary carries; no other config path is in it.
    (tmp_path / "usr/sbin/gdm3").write_bytes(b"\x7fELF\x00/etc/gdm3/daemon.conf\x00")
    done = run_setup_block(tmp_path)
    assert done.returncode == 0, done.stderr
    daemon_conf = tmp_path / "etc/gdm3/daemon.conf"
    assert autologin_user(daemon_conf) == "liveuser"
    # The image's own keys stay.
    assert "FallbackSession = tuna" in daemon_conf.read_text()


def test_sddm_without_a_config_dir_still_gets_the_autologin_dropin(tmp_path):
    (tmp_path / "usr/bin").mkdir(parents=True)
    (tmp_path / "usr/bin/sddm").write_bytes(b"\x7fELF")
    (tmp_path / "usr/share/wayland-sessions").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions/plasma.desktop").write_text("[Desktop Entry]\n")
    (tmp_path / "usr/share/xsessions").mkdir(parents=True)
    (tmp_path / "usr/share/xsessions/plasmax11.desktop").write_text("[Desktop Entry]\n")
    done = run_setup_block(tmp_path)
    assert done.returncode == 0, done.stderr
    dropin = configparser.ConfigParser()
    dropin.read(tmp_path / "etc/sddm.conf.d/medium-live.conf")
    assert dropin.get("Autologin", "User", fallback=None) == "liveuser"
    assert dropin.get("Autologin", "Session", fallback=None) == "plasma"


def test_opensuse_sysconfig_names_the_live_user(tmp_path):
    (tmp_path / "etc/gdm").mkdir(parents=True)
    (tmp_path / "etc/sysconfig").mkdir(parents=True)
    sysconfig = tmp_path / "etc/sysconfig/displaymanager"
    sysconfig.write_text('DISPLAYMANAGER_STARTS_XSERVER="yes"\nDISPLAYMANAGER_AUTOLOGIN=""\n')
    done = run_setup_block(tmp_path)
    assert done.returncode == 0, done.stderr
    values = dict(
        line.split("=", 1) for line in sysconfig.read_text().splitlines() if line and not line.startswith("#")
    )
    assert values["DISPLAYMANAGER_AUTOLOGIN"].strip('"') == "liveuser"
    assert values["DISPLAYMANAGER_STARTS_XSERVER"] == '"yes"'
