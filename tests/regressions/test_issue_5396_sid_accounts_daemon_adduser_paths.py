"""tunaOS#5396: flounder-sid first boot: adduser exits 71 under accounts-daemon.

Image-installer run 47052226564 (flounder-sid:gnome and flounder-sid:tuna):
GNOME Initial Setup showed "Failed to run adduser: Child process exited with
code 71" and made no account. accounts-daemon.service has
ProtectSystem=strict. Under systemd 263 the /run of the service is read-only,
so adduser cannot open its lock file /run/adduser (RET_LOCKFILE = 71). With
the lock writable, adduser exits 30 on /var/lib/adduser/state.lock.

Falsification: behavioural. Run the real build_scripts/apt-runtime-defaults.sh
against an empty root and read what systemd and tmpfiles read: the drop-in of
accounts-daemon.service and the tmpfiles.d entries. Remove the block and no
drop-in makes /run/adduser or /var/lib/adduser writable, so the tests fail.
"""

from __future__ import annotations

import configparser
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "apt-runtime-defaults.sh"
UNIT_D = "usr/lib/systemd/system/accounts-daemon.service.d"


def _apply(tree: Path) -> None:
    (tree / "etc").mkdir(exist_ok=True)
    subprocess.run(["bash", str(SCRIPT)], check=True, env={**os.environ, "ROOT": str(tree)})


def _service_values(tree: Path, key: str) -> list[str]:
    """Every value of [Service] KEY across the drop-ins, split like systemd does."""
    values: list[str] = []
    for conf in sorted((tree / UNIT_D).glob("*.conf")):
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.optionxform = str
        parser.read_string(conf.read_text())
        if parser.has_option("Service", key):
            values += parser.get("Service", key).split()
    return values


def _tmpfiles(tree: Path) -> list[list[str]]:
    lines = []
    for conf in sorted((tree / "usr/lib/tmpfiles.d").glob("*.conf")):
        for line in conf.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                lines.append(line.split())
    return lines


def test_the_adduser_lock_file_is_writable_for_accounts_daemon(tmp_path):
    _apply(tmp_path)
    writable = [p.lstrip("-+") for p in _service_values(tmp_path, "ReadWritePaths")]
    assert "/run/adduser" in writable
    # A bind mount needs the path to exist when the service starts; /run is empty at boot.
    created = [entry for entry in _tmpfiles(tmp_path) if entry[1] == "/run/adduser"]
    assert created and created[0][0] in {"f", "f+"}


def test_the_adduser_state_directory_is_writable_for_accounts_daemon(tmp_path):
    _apply(tmp_path)
    states = _service_values(tmp_path, "StateDirectory")
    writable = [p.lstrip("-+") for p in _service_values(tmp_path, "ReadWritePaths")]
    assert "adduser" in states or "/var/lib/adduser" in writable


def test_a_second_layer_changes_nothing(tmp_path):
    _apply(tmp_path)
    before = sorted(p.read_text() for p in (tmp_path / UNIT_D).glob("*.conf"))
    _apply(tmp_path)
    assert sorted(p.read_text() for p in (tmp_path / UNIT_D).glob("*.conf")) == before
