"""tunaOS#5352: the live session is of class `user` after greetd starts again.

wolffish:xfce (image-installer run 52987549899): userspace restarted in the same
kernel boot, so /run/greetd.run existed and greetd ran `default_session` instead
of `initial_session`. greetd gives that session XDG_SESSION_CLASS=greeter.
logind prefers a `user` session over a `greeter` one as the user's display
session, so the harness's SSH login took its place:

    c1 1000 liveuser seat0 5952  greeter tty1
    ActiveSession=c1
    msg="polkit denied" action=io.tunaos.Fisherman.ConfigureTarget uid=1000

polkit saw a remote subject (the installer runs under user@1000.service), and
the install never started. pam_env, ahead of pam_systemd in the PAM service of
default_session, sets the class back to `user`.

Falsification: on the unfixed tree the greetd-greeter service has no pam_env
line and there is no environment file.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[2] / "installer-medium" / "frontends" / "live-greeter.sh"
DISTRO = "#%PAM-1.0\nsession  required  pam_unix.so\nsession  optional  pam_systemd.so\n"


def autologin(root: Path) -> None:
    unit = root / "usr/lib/systemd/system/greetd.service"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text("[Service]\nExecStart=/usr/bin/greetd\n")
    alias = root / "etc/systemd/system/display-manager.service"
    alias.parent.mkdir(parents=True, exist_ok=True)
    if not alias.is_symlink():
        alias.symlink_to("/usr/lib/systemd/system/greetd.service")
    subprocess.run(
        ["bash", "-euc", f'. "{LIB}"; ml_greetd_autologin liveuser session'],
        env={**os.environ, "MEDIUM_LIVE_ROOT": str(root)},
        check=True,
    )


def greeter_lines(root: Path) -> list[str]:
    text = (root / "etc/pam.d/greetd-greeter").read_text()
    return [line for line in text.splitlines() if line and not line.startswith("#")]


@pytest.mark.parametrize("shipped", [None, "etc/pam.d", "usr/lib/pam.d"])
def test_the_greeter_service_opens_a_user_session(tmp_path, shipped):
    if shipped:
        (tmp_path / shipped).mkdir(parents=True)
        (tmp_path / shipped / "greetd-greeter").write_text(DISTRO)
    autologin(tmp_path)
    autologin(tmp_path)  # a second run adds nothing

    lines = greeter_lines(tmp_path)
    ours = [i for i, line in enumerate(lines) if "pam_env.so" in line and "envfile=" in line]
    assert len(ours) == 1, lines
    systemd = next(i for i, line in enumerate(lines) if "pam_systemd.so" in line)
    assert ours[0] < systemd
    envfile = lines[ours[0]].split("envfile=")[1].split()[0]
    assert (tmp_path / envfile.lstrip("/")).read_text() == "XDG_SESSION_CLASS=user\n"
    if shipped:
        # The distro's own stack is kept.
        assert set(DISTRO.splitlines()[1:]) <= set(lines)
