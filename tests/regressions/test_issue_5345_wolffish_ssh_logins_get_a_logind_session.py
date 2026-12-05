"""tunaOS#5345: wolffish SSH logins got no logind session and no XDG_RUNTIME_DIR.

image-installer run 47514541472 (wolffish:gnome) reached the live guest over
SSH, but stage 1 failed with "no readiness stamp below $XDG_RUNTIME_DIR". The
probe's own output: "Failed to connect to user scope bus ... $XDG_RUNTIME_DIR
not defined", and `loginctl list-sessions` showed no SSH session. Wolfi's
sshd_config keeps the default `UsePAM no`, and its openssh ships no
/etc/pam.d/sshd, so sshd never ran pam_systemd.

system_files_overrides/wolffish now sets `UsePAM yes` and ships a sshd PAM
service whose session stack includes base-session (pam_systemd). Measured in a
container booted with systemd: root and liveuser logins over SSH get
XDG_RUNTIME_DIR=/run/user/<uid> and a logind session.

Falsification: drop the UsePAM drop-in or the base-session line and the tests fail.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVERRIDES = ROOT / "system_files_overrides/wolffish"


def rows(path: Path) -> list[list[str]]:
    return [line.split() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def test_sshd_uses_pam():
    dropins = sorted((OVERRIDES / "etc/ssh/sshd_config.d").glob("*.conf"))
    settings = {row[0].lower(): row[1].lower() for path in dropins for row in rows(path) if len(row) == 2}
    assert settings.get("usepam") == "yes"


def test_the_sshd_session_stack_registers_with_logind():
    stack = rows(OVERRIDES / "etc/pam.d/sshd")
    session = [row for row in stack if row[0] == "session"]
    # Wolfi's base-session includes base-session-noninteractive, which runs pam_systemd.
    assert ["session", "include", "base-session"] in session
    # Nothing in this file may stop the session stack before base-session.
    for row in session[:session.index(["session", "include", "base-session"])]:
        assert row[1] == "optional", row
    for kind in ("auth", "account", "password"):
        assert any(row[0] == kind and row[1] == "include" for row in stack), kind
    assert re.search(r"^#%PAM-1\.0", (OVERRIDES / "etc/pam.d/sshd").read_text(encoding="utf-8"))
