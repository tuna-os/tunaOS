"""tunaOS#5384: each LightDM session on sailfin:xfce ran a missing sys.xsession.

The sailfin:xfce live medium stayed at the "Live User" greeter with the
autologin set (image-installer run 47052226564, usb-1-live-boot.png). openSUSE's
xdm scripts set XDMDIR=/usr/$XETCDIR/xdm, and Xsession runs
"$XDMDIR/sys.xsession" for a named session. Containerfile.opensuse moves
/usr/etc into /etc and deletes it, so the image's Xsession printed
"/usr//etc/X11/xdm/sys.xsession: No such file or directory" and the session
ended at once (image sha256:61010268d09d).

The test holds that repoint-usr-etc.sh points XDMDIR of the xdm scripts at the
/etc copy when /usr/etc/X11/xdm is gone, that it changes nothing when
/usr/etc/X11/xdm exists, and that the live layer runs the script, so the medium
of a published image that predates the image fix is correct too.

Falsification: behavioural for the script. A fixture Xsession with openSUSE's
XDMDIR line runs under bash against a scratch root, and the test reads which
sys.xsession it would run. Remove the XDMDIR block from
build_scripts/bootc/repoint-usr-etc.sh and
test_xsession_runs_the_sys_xsession_that_exists fails. Structural for the
wiring: remove the COPY/RUN from installer-medium/Containerfile.live, or the
--build-context from build-live-image.sh, and the matching test fails.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/bootc/repoint-usr-etc.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"
BUILD_LIVE = ROOT / "installer-medium/build-live-image.sh"

# The lines of openSUSE's xdm scripts that set the directory
# (ghcr.io/tuna-os/sailfin:xfce, /etc/X11/xdm, xdm 1.1.x).
XDM_LINES = {
    "Xsession": "    XETCDIR=/etc/X11\n     XDMDIR=/usr/$XETCDIR/xdm\n",
    "Xstartup": "  ETCDIR=/etc/X11\n  XDMDIR=/usr/${ETCDIR}/xdm\n",
    "Xreset": "  ETCDIR=/etc/X11\n  XDMDIR=/usr/${ETCDIR}/xdm\n",
    "RunChooser": " ETCDIR=/etc/X11\n XDMDIR=/usr/${ETCDIR}/xdm\n",
}


def _tree(root: Path, keep_usr_etc: bool = False) -> Path:
    xdm = root / "etc/X11/xdm"
    xdm.mkdir(parents=True)
    for name, lines in XDM_LINES.items():
        (xdm / name).write_text(f"#!/bin/sh\n{lines}echo \"$XDMDIR\"\n")
    (xdm / "sys.xsession").write_text("#!/bin/sh\n")
    if keep_usr_etc:
        (root / "usr/etc/X11/xdm").mkdir(parents=True)
    return xdm


def _repoint(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), str(root)], capture_output=True, text=True, check=True)


def _xdmdir(script: Path) -> str:
    """The XDMDIR that the script sets, read by running its own lines in bash."""
    return subprocess.run(["bash", str(script)], capture_output=True, text=True, check=True).stdout.strip()


def test_xsession_runs_the_sys_xsession_that_exists(tmp_path):
    xdm = _tree(tmp_path)
    assert not (tmp_path / _xdmdir(xdm / "Xsession").lstrip("/") / "sys.xsession").exists()
    _repoint(tmp_path)
    for name in XDM_LINES:
        assert _xdmdir(xdm / name) == "/etc/X11/xdm", name
    assert (tmp_path / _xdmdir(xdm / "Xsession").lstrip("/") / "sys.xsession").is_file()


def test_a_second_run_changes_nothing(tmp_path):
    xdm = _tree(tmp_path)
    _repoint(tmp_path)
    before = {p.name: p.read_text() for p in xdm.iterdir()}
    result = _repoint(tmp_path)
    assert {p.name: p.read_text() for p in xdm.iterdir()} == before
    assert "XDMDIR" not in result.stdout


def test_an_image_that_keeps_usr_etc_is_left_alone(tmp_path):
    xdm = _tree(tmp_path, keep_usr_etc=True)
    _repoint(tmp_path)
    assert _xdmdir(xdm / "Xsession") == "/usr//etc/X11/xdm"


def test_no_etc_copy_means_no_rewrite(tmp_path):
    xdm = _tree(tmp_path)
    (xdm / "sys.xsession").unlink()
    _repoint(tmp_path)
    assert _xdmdir(xdm / "Xsession") == "/usr//etc/X11/xdm"


def _code(path: Path) -> str:
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def test_the_live_layer_runs_the_script_from_the_bootc_context():
    live = _code(LIVE)
    copy = live.index("COPY --from=bootc repoint-usr-etc.sh")
    run = live.index("bash /tmp/medium-repoint-usr-etc.sh", copy)
    # On the cell image, after the payload: the last stage starts at the
    # second FROM.
    assert live.index("FROM ${SOURCE_IMAGE}") < copy < run
    build = _code(BUILD_LIVE)
    assert '--build-context "bootc=${HERE}/../build_scripts/bootc"' in build
    assert (ROOT / "build_scripts/bootc/repoint-usr-etc.sh").is_file()
