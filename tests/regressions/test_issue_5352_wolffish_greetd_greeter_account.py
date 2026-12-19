"""tunaOS#5352: the wolffish greetd greeter account exists and is in video.

build-wolffish run 47890637345 (wolffish:xfce) stopped in greetd-gtkgreet.sh
with "no greetd greeter account found (tried: greetd, greeter, _greetd)".
Wolfi runs no systemd-sysusers when a package is installed, so greetd's
sysusers.d account did not exist at build time. The greetd recipe now applies
it (tunaos-packages #1203), and the wolffish desktop stage runs
verify-greetd-greeter-account.sh: the account config.toml names must exist
and be in video, or the greeter cannot open the DRM device.

Falsification: drop the check from Containerfile.wolfi's desktop stage, or
make the script accept a missing account or a missing video membership, and
a test fails.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-greetd-greeter-account.sh"


def _tree(tmp_path, passwd, group, config='[default_session]\ncommand = "x"\nuser = "greeter"\n'):
    (tmp_path / "etc/greetd").mkdir(parents=True)
    if config is not None:
        (tmp_path / "etc/greetd/config.toml").write_text(config)
    (tmp_path / "etc/passwd").write_text(passwd)
    (tmp_path / "etc/group").write_text(group)
    return subprocess.run([str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True)


PASSWD = "root:x:0:0:root:/root:/bin/sh\ngreeter:x:999:999:greetd greeter:/var/lib/greetd:/usr/bin/nologin\n"


def test_an_account_in_video_passes(tmp_path):
    done = _tree(tmp_path, PASSWD, "root:x:0:\nvideo:x:27:greeter,root\ngreeter:x:999:\n")
    assert done.returncode == 0, done.stdout
    assert "TUNAOS_GREETD_ACCOUNT_OK user=greeter" in done.stdout


def test_a_missing_account_fails(tmp_path):
    done = _tree(tmp_path, "root:x:0:0:root:/root:/bin/sh\n", "video:x:27:root\n")
    assert done.returncode == 1
    assert "reason=no-user" in done.stdout


@pytest.mark.parametrize("group", ["video:x:27:root\n", "root:x:0:\n", "video:x:27:greeter2\n"])
def test_an_account_outside_video_fails(tmp_path, group):
    done = _tree(tmp_path, PASSWD, group)
    assert done.returncode == 1
    assert "reason=not-in-video" in done.stdout


def test_an_image_without_greetd_passes(tmp_path):
    done = _tree(tmp_path, PASSWD, "video:x:27:\n", config=None)
    assert done.returncode == 0
    assert "SKIP" in done.stdout


def test_the_wolffish_desktop_stage_runs_the_check_after_the_install():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = text[text.index("AS desktop\n"):]
    stage = stage[:stage.index("\nFROM ")]
    install = stage.index("install-desktop.sh")
    check = stage.index("verify-greetd-greeter-account.sh")
    assert install < check
    assert re.search(r"^RUN .*\n.*verify-greetd-greeter-account\.sh", stage[install:], re.M)
