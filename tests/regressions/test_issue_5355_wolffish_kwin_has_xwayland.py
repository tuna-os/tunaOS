"""tunaOS#5355: the wolffish KWin supports the --xwayland its session unit uses.

plasma-kwin_wayland.service starts "kwin_wayland_wrapper --xwayland". The Wolfi
kwin was built with KWIN_BUILD_X11=OFF, which also drops Xwayland support, so
on the wolffish:kde medium kwin exited with "kwin: Unknown option 'xwayland'"
until systemd gave up, and the Plasma session ended (image-installer run
48824663467; fixed in tuna-os/tunaos-packages #1233). The wolffish desktop
stage now runs verify-kwin-xwayland.sh: a kwin whose unit asks for --xwayland
must link libxcb-composite, which only an X11 build does.

Falsification: drop the check from Containerfile.wolfi's desktop stage, or make
the script accept a libkwin without libxcb-composite, and a test fails.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-kwin-xwayland.sh"
UNIT = "[Service]\nExecStart=/usr/bin/kwin_wayland_wrapper --xwayland\n"


def _tree(tmp_path, unit=UNIT, lib=b"\x7fELF libxcb-composite.so.0 libQt6Core.so.6"):
    if unit is not None:
        (tmp_path / "usr/lib/systemd/user").mkdir(parents=True)
        (tmp_path / "usr/lib/systemd/user/plasma-kwin_wayland.service").write_text(unit)
    if lib is not None:
        (tmp_path / "usr/lib").mkdir(parents=True, exist_ok=True)
        (tmp_path / "usr/lib/libkwin.so.6").write_bytes(lib)
    return subprocess.run([str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True)


def test_an_x11_kwin_passes(tmp_path):
    done = _tree(tmp_path)
    assert done.returncode == 0, done.stdout
    assert "TUNAOS_KWIN_XWAYLAND_OK" in done.stdout


def test_a_kwin_without_x11_support_fails(tmp_path):
    done = _tree(tmp_path, lib=b"\x7fELF libQt6Core.so.6 libwayland-server.so.0")
    assert done.returncode == 1
    assert "reason=no-x11-support" in done.stdout


def test_a_unit_without_libkwin_fails(tmp_path):
    done = _tree(tmp_path, lib=None)
    assert done.returncode == 1
    assert "reason=no-libkwin" in done.stdout


def test_an_image_without_a_kwin_session_passes(tmp_path):
    done = _tree(tmp_path, unit=None, lib=None)
    assert done.returncode == 0
    assert "SKIP" in done.stdout


def test_the_wolffish_desktop_stage_runs_the_check_after_the_install():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = text[text.index("AS desktop\n"):]
    stage = stage[:stage.index("\nFROM ")]
    install = stage.index("install-desktop.sh")
    check = stage.index("verify-kwin-xwayland.sh")
    assert install < check
    assert re.search(r"^RUN .*\n.*verify-kwin-xwayland\.sh", stage[install:], re.MULTILINE)
