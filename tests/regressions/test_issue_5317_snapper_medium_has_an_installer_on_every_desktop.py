"""tunaOS#5317: only the GNOME image of Snapper carried an installer.

snapper/medium-payload.sh built a frontend for GNOME and printed a warning for
the other desktops, so their images could boot as a medium and show nothing.
The test installs each desktop's real frontend (a stub stands for the built
program) and runs the real medium-session.sh on it.

Falsification: behavioral. Return before the unit is written, keep the
50-* boot hooks, or start the unit of a desktop other than GNOME from
graphical-session.target, and the cases of that desktop fail.
"""
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FE = ROOT / "installer-medium/frontends"
UNIT = "usr/lib/systemd/user/snapper-live-installer.service"
CONFIG = tomllib.loads((ROOT / "tunaos.toml").read_text())
RECORD = next(s for s in CONFIG["sibling_images"] if s["id"] == "snapper")
DESKTOPS = [d.lower() for d in RECORD["desktops"]]
ON_GNOME_SETUP = {"gnome", "tuna"}


def program(desktop):
    return "gnome-setup" if desktop in ON_GNOME_SETUP else f"bootc-installer-{desktop}"


@pytest.fixture(params=DESKTOPS)
def staged(request, tmp_path):
    desktop = request.param
    payload = tmp_path / "work" / ("gnome-setup" if desktop in ON_GNOME_SETUP else f"{desktop}-rune")
    binary = payload / "usr/bin" / program(desktop)
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    out = tmp_path / "out"
    (out / "usr/share/snapper").mkdir(parents=True)
    env = {**os.environ, "MEDIUM_PAYLOAD": str(tmp_path / "work"), "MEDIUM_GNOME_FRONTEND": "gnome-setup"}
    for command in ([FE / "install-frontend.sh", desktop, out], [ROOT / "snapper/medium-session.sh", desktop, out]):
        r = subprocess.run(list(map(str, command)), env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    return desktop, out


def test_a_user_unit_starts_the_installer(staged):
    desktop, out = staged
    unit = (out / UNIT).read_text()
    target = re.search(r"^WantedBy=(.*)$", unit, re.M).group(1)
    # Only GNOME's session starts graphical-session.target in the user's manager.
    assert target == ("graphical-session.target" if desktop == "gnome" else "default.target")
    assert (out / f"usr/lib/systemd/user/{target}.wants/{Path(UNIT).name}").exists()
    command = re.search(r"^ExecStart=(.*)$", unit, re.M).group(1)
    # From the unit to the program, through the launchers that it names.
    seen, todo = set(), [command]
    while todo:
        for path in re.findall(r"/usr/(?:libexec|bin)/[\w.-]+", todo.pop()):
            file = out / path.lstrip("/")
            if path not in seen and file.is_file():
                seen.add(path)
                todo.append(file.read_text())
    assert f"/usr/bin/{program(desktop)}" in seen
    # Not twice: the session has no autostart entry of its own.
    assert not list((out / "etc/xdg/autostart").glob("*"))


def test_no_boot_hook_needs_another_display_manager(staged):
    desktop, out = staged
    hooks = {p.name for p in (out / "usr/lib/medium-live/live-setup.d").glob("50-*")}
    assert not hooks
    recorded = (out / f"usr/share/medium-live/payload.d/{desktop}.list").read_text()
    assert "/live-setup.d/50-" not in recorded


def test_every_desktop_has_a_cell_with_its_own_payload():
    cells = {c["cell"]: c for c in CONFIG["installer_medium"]["cells"]}
    for desktop in DESKTOPS:
        assert cells[f"snapper:{desktop}"]["live_payload"] == "image"
