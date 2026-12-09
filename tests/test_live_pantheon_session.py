"""installer-medium/live-pantheon-session.sh sets the X11 login only where it exists.

gurnard:pantheon needs user-session=pantheon (run 46120510316: the Wayland
default ended at once without a GPU). Arch's pantheon-session 8.1.0 ships no
X11 session, so the same drop-in on marlin would name a session that does not
exist.

Falsification: make the script write the drop-in unconditionally and
test_a_wayland_only_image_keeps_the_greeter_default fails; remove the RUN from
Containerfile.live and test_the_medium_runs_it fails.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "installer-medium/live-pantheon-session.sh"
DROPIN = "etc/lightdm/lightdm.conf.d/60-tunaos-pantheon-x11.conf"


def run(root: Path) -> None:
    subprocess.run(["sh", str(SCRIPT)], env={"PANTHEON_ROOT": str(root), "PATH": "/usr/bin:/bin"}, check=True)


def test_an_x11_image_logs_in_to_the_x11_session(tmp_path):
    (tmp_path / "usr/share/xsessions").mkdir(parents=True)
    (tmp_path / "usr/share/xsessions/pantheon.desktop").write_text("[Desktop Entry]\n")
    run(tmp_path)
    assert "\n[Seat:*]\nuser-session=pantheon\n" in (tmp_path / DROPIN).read_text()


def test_a_wayland_only_image_keeps_the_greeter_default(tmp_path):
    (tmp_path / "usr/share/wayland-sessions").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions/pantheon-wayland.desktop").write_text("[Desktop Entry]\n")
    run(tmp_path)
    assert not (tmp_path / DROPIN).exists()


def test_the_medium_runs_it():
    last_stage = (ROOT / "installer-medium/Containerfile.live").read_text().split("FROM ${SOURCE_IMAGE}", 1)[1]
    assert "sh /tmp/medium-live-pantheon-session.sh" in last_stage
