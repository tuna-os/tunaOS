"""tunaOS#5355: the wolffish SDDM greeter account exists in the built image.

SDDM runs its greeter as the account sysusers.d/sddm.conf declares. Wolfi
runs no systemd-sysusers when a package is installed, so the sddm recipe
applies the entry in post-install. melange tests run in an apko image, which
runs no install scriptlets ("getent passwd sddm" exited 2 there,
tunaos-packages run 48353085792), so the image check is what proves the
scriptlet ran: the wolffish desktop stage runs verify-sddm-greeter-account.sh
after install-desktop.sh.

Falsification: drop the check from Containerfile.wolfi's desktop stage, or
make the script accept a missing account, and a test fails.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-sddm-greeter-account.sh"

SYSUSERS = 'u sddm - "SDDM Greeter Account" /var/lib/sddm\n'


def _tree(tmp_path, passwd, sysusers=SYSUSERS):
    (tmp_path / "etc").mkdir(parents=True)
    (tmp_path / "etc/passwd").write_text(passwd)
    if sysusers is not None:
        (tmp_path / "usr/lib/sysusers.d").mkdir(parents=True)
        (tmp_path / "usr/lib/sysusers.d/sddm.conf").write_text(sysusers)
    return subprocess.run([str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True)


def test_the_declared_account_passes(tmp_path):
    done = _tree(tmp_path, "root:x:0:0:root:/root:/bin/sh\nsddm:x:990:990::/var/lib/sddm:/usr/bin/nologin\n")
    assert done.returncode == 0, done.stdout
    assert "TUNAOS_SDDM_ACCOUNT_OK user=sddm" in done.stdout


def test_a_missing_account_fails(tmp_path):
    done = _tree(tmp_path, "root:x:0:0:root:/root:/bin/sh\n")
    assert done.returncode == 1
    assert "reason=no-user" in done.stdout


def test_a_sysusers_file_without_a_user_line_fails(tmp_path):
    done = _tree(tmp_path, "root:x:0:0:root:/root:/bin/sh\n", sysusers="g sddm -\n")
    assert done.returncode == 1
    assert "reason=no-user-line" in done.stdout


def test_an_image_without_sddm_passes(tmp_path):
    done = _tree(tmp_path, "root:x:0:0:root:/root:/bin/sh\n", sysusers=None)
    assert done.returncode == 0
    assert "SKIP" in done.stdout


def test_the_wolffish_desktop_stage_runs_the_check_after_the_install():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = text[text.index("AS desktop\n"):]
    stage = stage[:stage.index("\nFROM ")]
    install = stage.index("install-desktop.sh")
    check = stage.index("verify-sddm-greeter-account.sh")
    assert install < check
    assert re.search(r"^RUN .*\n.*verify-sddm-greeter-account\.sh", stage[install:], re.M)
