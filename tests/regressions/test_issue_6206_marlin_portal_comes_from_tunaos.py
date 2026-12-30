"""tunaOS#6206: Marlin shipped Arch's xdg-desktop-portal-gnome, not TunaOS's.

pacman takes the first repository that provides a name and does not compare
versions, so [tunaos] must precede [extra], and the build must refuse a portal
that did not come from [tunaos].

Falsification: behavioural. It runs arch-tunaos-repo.sh and the installer's
portal block, and fails on the unfixed tree, which has neither.
"""
import os
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO_SCRIPT = ROOT / "build_scripts/desktop/arch-tunaos-repo.sh"
INSTALLER = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
CONTAINERFILE = (ROOT / "Containerfile.arch").read_text()
DESKTOPS = tomllib.loads((ROOT / "tunaos.toml").read_text())["desktops"]
PORTAL = "xdg-desktop-portal-gnome"
STOCK = "[options]\n\n[core]\nInclude = /m\n\n[extra]\nInclude = /m\n"


def stub(bin_dir, name, body):
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def repo_script(tmp_path, action, conf):
    for name in ("pacman", "pacman-key", "pacman-conf"):
        stub(tmp_path, name, "exit 0")
    env = os.environ | {"PATH": f"{tmp_path}:{os.environ['PATH']}",
                        "TUNAOS_PACMAN_CONF": str(conf), "TUNAOS_REPO_SHIM_PRESENT": "0"}
    return subprocess.run(["bash", str(REPO_SCRIPT), action], env=env,
                          capture_output=True, text=True)


def test_tunaos_precedes_extra_and_can_be_removed(tmp_path):
    conf = tmp_path / "pacman.conf"
    conf.write_text(STOCK)
    result = repo_script(tmp_path, "add", conf)
    assert result.returncode == 0, result.stderr
    lines = conf.read_text().splitlines()
    assert lines.index("[tunaos]") < lines.index("[extra]")
    assert "Server = https://repo.tunaos.org/pacman/arch/$arch" in lines
    assert "SigLevel = Required DatabaseOptional" in lines

    assert repo_script(tmp_path, "remove", conf).returncode == 0
    assert "tunaos" not in conf.read_text()
    assert "[extra]\nInclude = /m" in conf.read_text()


def test_a_config_without_extra_fails(tmp_path):
    conf = tmp_path / "pacman.conf"
    conf.write_text("[options]\n")
    assert repo_script(tmp_path, "add", conf).returncode != 0


@pytest.mark.parametrize("stage", ["gnome", "niri", "tuna"])
def test_every_stage_that_installs_the_portal_adds_the_repository(stage):
    assert PORTAL in DESKTOPS[f"{stage}-arch"]["packages"]["pacman"]["required"]
    body = CONTAINERFILE.split(f"FROM base-no-de AS {stage}\n")[1].split("\nFROM ")[0]
    assert body.index("arch-tunaos-repo.sh add") < body.index(f"install-desktop.sh {stage}")


def install_portal(tmp_path, installed):
    """Run the installer's portal block against a pacman that reports `installed`."""
    start = INSTALLER.index("# >>> tunaos portal")
    block = INSTALLER[start:INSTALLER.index("# <<< tunaos portal")]
    stub(tmp_path, "pacman", f'''echo "$*" >>"{tmp_path}/calls"
case "$1" in
-Si) printf 'Repository      : tunaos\\nVersion         : 51.0-2.1\\n' ;;
-Q) echo "{PORTAL} {installed}" ;;
esac''')
    env = os.environ | {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    return subprocess.run(["bash", "-euo", "pipefail", "-c", f"_TD_PKGS=(gdm {PORTAL})\n{block}"],
                          env=env, capture_output=True, text=True)


def test_the_portal_is_reinstalled_from_tunaos(tmp_path):
    result = install_portal(tmp_path, "51.0-2.1")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "calls").read_text().splitlines()
    install = [c for c in calls if c.startswith("-S ")]
    assert install == [f"-S --noconfirm tunaos/{PORTAL}"]


def test_the_build_fails_on_archs_portal(tmp_path):
    result = install_portal(tmp_path, "51.0-2")
    assert result.returncode != 0
    assert "51.0-2.1" in result.stderr
