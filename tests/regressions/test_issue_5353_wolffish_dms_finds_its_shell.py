"""tunaOS#5353: a session that runs DMS can find its UI.

DMS 2.1 resolves its UI from -c, DMS_SHELL_DIR, a running instance, then an
embedded copy; it no longer searches /usr/share/quickshell/dms. The Wolfi dms
is built without the embedded UI, so dms.service exited at every start with
"this dms build has no embedded UI; pass -c <dir> or set DMS_SHELL_DIR" and
niri showed a grey screen (image-installer run 48690694437).
tunaos-packages#1229 ships DMS_SHELL_DIR in /usr/lib/environment.d; the
wolffish desktop stage now runs verify-dms-shell-dir.sh.

Falsification: drop the check from Containerfile.wolfi or make the script pass
without DMS_SHELL_DIR, and a test fails.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-dms-shell-dir.sh"


def _tree(tmp_path, env=None, shell=True, dms=True):
    if dms:
        b = tmp_path / "usr/bin/dms"
        b.parent.mkdir(parents=True)
        b.write_text("#!/bin/sh\n")
        b.chmod(0o755)
    if shell:
        q = tmp_path / "usr/share/quickshell/dms/shell.qml"
        q.parent.mkdir(parents=True)
        q.write_text("// shell\n")
    if env is not None:
        e = tmp_path / "usr/lib/environment.d/60-dms-shell-dir.conf"
        e.parent.mkdir(parents=True)
        e.write_text(env)
    return subprocess.run([str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True)


def test_dms_with_its_shell_dir_passes(tmp_path):
    done = _tree(tmp_path, env="DMS_SHELL_DIR=/usr/share/quickshell/dms\n")
    assert done.returncode == 0 and "dir=/usr/share/quickshell/dms" in done.stdout


def test_dms_without_shell_dir_fails(tmp_path):
    done = _tree(tmp_path, env=None)
    assert done.returncode == 1 and "no DMS_SHELL_DIR" in done.stdout


def test_a_shell_dir_without_shell_qml_fails(tmp_path):
    done = _tree(tmp_path, env="DMS_SHELL_DIR=/usr/share/quickshell/dms\n", shell=False)
    assert done.returncode == 1 and "shell.qml is missing" in done.stdout


def test_an_image_without_dms_passes(tmp_path):
    done = _tree(tmp_path, env=None, shell=False, dms=False)
    assert done.returncode == 0 and "SKIP" in done.stdout


def test_the_wolffish_desktop_stage_runs_the_check():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = text[text.index("AS desktop\n"):]
    stage = stage[:stage.index("\nFROM ")]
    assert stage.index("install-desktop.sh") < stage.index("verify-dms-shell-dir.sh")
