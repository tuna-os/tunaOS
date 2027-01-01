"""tunaOS#5317: only the GNOME image of Snapper carried an installer.

snapper/medium-payload.sh built a frontend for GNOME and printed a warning for
the other desktops, so their images could boot as a medium and show nothing.
The test runs the real desktop dispatch of medium-payload.sh, the real
install.sh of each frontend and the real medium-session.sh. Only apt and the
compilers are stubs.

Falsification: behavioral. Remove a desktop from the dispatch, return before
the unit is written, keep the
50-* boot hooks, or start the unit of a desktop other than GNOME from
graphical-session.target, and the cases of that desktop fail.
"""
import re
import shutil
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
    frontends = tmp_path / "src/frontends"
    shutil.copytree(FE, frontends)
    # What stands for a compiler: `build.sh OUTDIR` leaves the program there.
    tree = "gnome-setup" if desktop in ON_GNOME_SETUP else f"{desktop}-rune"
    build = frontends / desktop / "build.sh"
    assert build.is_file()
    build.unlink()
    build.write_text(f'#!/bin/sh\ninstall -D -m 0755 /dev/null "$1/{tree}/usr/bin/{program(desktop)}"\n')
    build.chmod(0o755)
    payload = (ROOT / "snapper/medium-payload.sh").read_text()
    dispatch = payload[payload.index('case "${DESKTOP}" in\n'):]
    dispatch = dispatch[:dispatch.index("\nesac\n") + len("\nesac\n")]
    assert "/usr/local/bin/medium-session.sh " in payload[payload.index(dispatch) + len(dispatch):]
    base = tmp_path / "target"
    for triplet in ("x86_64-linux-gnu", "aarch64-linux-gnu"):
        libc = base / "usr/lib" / triplet / "libc.so.6"
        libc.parent.mkdir(parents=True)
        libc.write_text("GNU C Library stable release version 2.43.\n")
    out = tmp_path / "out"
    script = (
        f'set -euo pipefail; apt-get() {{ :; }}; DESKTOP={desktop}; SRC={tmp_path}/src; OUT={out}; mkdir -p "$OUT"\n'
        + dispatch.replace("/target/", f"{base}/").replace(" /work\n", f" {tmp_path}/work\n")
        .replace("MEDIUM_PAYLOAD=/work", f"MEDIUM_PAYLOAD={tmp_path}/work")
        + f'{ROOT}/snapper/medium-session.sh "$DESKTOP" "$OUT"\n'
    )
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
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
    # Only wayland-0 is a file to wait for. GNOME names its display otherwise.
    assert ("until " in command) == (desktop != "gnome")
    assert command.count("$$") == (1 if desktop == "gnome" else 0), command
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
    assert not hooks & {f"50-{desktop}-session", f"50-{desktop}-autologin"}
    recorded = (out / f"usr/share/medium-live/payload.d/{desktop}.list").read_text()
    assert "/live-setup.d/50-" not in recorded


def test_the_installer_is_in_no_menu(staged):
    """The image keeps the entry after an install, and it has no live check."""
    _, out = staged
    for entry in (out / "usr/share/applications").glob("*.desktop"):
        assert re.findall(r"^NoDisplay=(.*)$", entry.read_text(), re.M) == ["true"], entry.name


def test_cosmic_does_not_go_idle_during_an_install(staged, tmp_path):
    desktop, out = staged
    hook = out / "usr/lib/medium-live/live-setup.d/50-snapper-cosmic-idle"
    assert hook.exists() == (desktop == "cosmic")
    if desktop != "cosmic":
        return
    home = tmp_path / "home"
    home.mkdir()
    user = subprocess.check_output(["id", "-un"], text=True).strip()
    subprocess.run([str(hook), user], env={"PATH": "/usr/bin:/bin", "MEDIUM_LIVE_HOME": str(home)}, check=True)
    # XDG_CONFIG_HOME of the session snap.
    recipe = (ROOT / "snapper/snaps/cosmic-desktop-session/snap/snapcraft.yaml").read_text()
    assert re.search(r"XDG_CONFIG_HOME: \$SNAP_USER_COMMON/\.config$", recipe, re.M)
    idle = home / "snap/cosmic-desktop-session/common/.config/cosmic/com.system76.CosmicIdle/v1"
    assert (idle / "suspend_on_ac_time").read_text() == "None"


def test_every_desktop_has_a_cell_with_its_own_payload():
    cells = {c["cell"]: c for c in CONFIG["installer_medium"]["cells"]}
    for desktop in DESKTOPS:
        assert cells[f"snapper:{desktop}"]["live_payload"] == "image"
