"""tunaOS#5353: the wolffish greeter's cage loads its libraries.

The published cage package named no dependency on wlroots (wlroots 0.20's
unversioned libwlroots-0.20.so gets no melange so: provide), so apk installed
cage without it. The installed wolffish:niri system showed only "cage: error
while loading shared libraries: libwlroots-0.20.so" where the login screen
should be (image-installer run 48614985222). tunaos-packages#1226 adds the
dependency; the wolffish desktop stage now runs verify-greeter-cage-loads.sh.

Falsification: drop the check from Containerfile.wolfi or make the script
accept a cage that prints the loader error, and a test fails.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-greeter-cage-loads.sh"


def _run(tmp_path, body):
    if body is not None:
        cage = tmp_path / "usr/bin/cage"
        cage.parent.mkdir(parents=True)
        cage.write_text("#!/bin/sh\n" + body)
        cage.chmod(0o755)
    return subprocess.run([str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True)


def test_a_cage_that_loads_passes(tmp_path):
    done = _run(tmp_path, 'echo "Usage: cage [OPTIONS] [--] [APPLICATION...]"\n')
    assert done.returncode == 0 and "TUNAOS_GREETER_CAGE_OK" in done.stdout


def test_a_cage_missing_a_library_fails(tmp_path):
    done = _run(tmp_path, 'echo "cage: error while loading shared libraries: libwlroots-0.20.so: cannot open shared object file" >&2\nexit 127\n')
    assert done.returncode == 1 and "libwlroots-0.20.so" in done.stdout


def test_an_image_without_cage_passes(tmp_path):
    done = _run(tmp_path, None)
    assert done.returncode == 0 and "SKIP" in done.stdout


def test_the_wolffish_desktop_stage_runs_the_check():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = text[text.index("AS desktop\n"):]
    stage = stage[:stage.index("\nFROM ")]
    assert stage.index("install-desktop.sh") < stage.index("verify-greeter-cage-loads.sh")
