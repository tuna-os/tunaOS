"""tunaOS#4928: a desktop script's apt package list must install orca.

grouper:xfce failed every nightly Build Grouper run from 2026-11-26 (run
45885597340) to run 46536863733, on amd64 and arm64. The xfce stage of
Containerfile.ubuntu runs `desktop/xfce.sh base`, whose apt branch has its
own pkg_install list. That list does not come from tunaos.toml, so the orca
that tests/test_every_desktop_ships_a_screen_reader.py requires in every
[desktops.*.packages] list never reached it. The desktop contract
(require_screen_reader in verify-desktop-experience.sh, tunaOS#5015) then
stopped the build: `missing required command: orca (the screen reader)`.
flounder:xfce did not fail: Containerfile.debian installs XFCE through
install-desktop.sh, which reads the tunaos.toml list.

Falsification: behavioural for xfce.sh — the test runs the real apt branch
with lib.sh replaced by a stub that records each pkg_install argument, then
runs the real require_screen_reader against a PATH that holds only the
recorded commands. Remove orca from the list and the contract fails (test
fails). Structural for discovery: every Containerfile stage that runs a
`desktop/<name>.sh base` script must have an apt branch that names orca in a
pkg_install call; remove orca from niri.sh and that case fails.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "build_scripts" / "desktop"
CONTRACT = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text(encoding="utf-8")
LIB_SOURCE = "source /run/context/build_scripts/lib.sh"


def _per_desktop_scripts() -> list[str]:
    """Scripts a Containerfile stage runs directly, outside install-desktop.sh."""
    names: set[str] = set()
    for containerfile in ROOT.glob("Containerfile.*"):
        text = containerfile.read_text(encoding="utf-8")
        names |= set(re.findall(r"build_scripts/desktop/([a-z0-9-]+)\.sh base", text))
    return sorted(names)


def _apt_branch(script: str) -> str:
    text = (DESKTOP / f"{script}.sh").read_text(encoding="utf-8")
    start = text.index('if [[ "$PKG_MGR" == "apt" ]]; then')
    end = text.index("\n\t\texit 0\n", start)
    return text[start:end]


def test_discovery_finds_the_grouper_xfce_script():
    assert "xfce" in _per_desktop_scripts()


@pytest.mark.parametrize("script", _per_desktop_scripts())
def test_the_apt_branch_installs_orca(script):
    branch = _apt_branch(script)
    calls = re.findall(r"pkg_install((?:[^\n]*\\\n)*[^\n]*)", branch)
    packages = {word for call in calls for word in call.replace("\\", " ").split()}
    assert "orca" in packages, f"{script}.sh installs no screen reader on apt"


def test_the_xfce_apt_image_passes_the_screen_reader_contract(tmp_path):
    record = tmp_path / "installed"
    stub = tmp_path / "lib.sh"
    stub.write_text(
        "PKG_MGR=apt\n"
        "rpmdb_stage2_guard() { :; }\n"
        "systemctl() { :; }\n"
        f'pkg_install() {{ printf "%s\\n" "$@" >>"{record}"; }}\n',
        encoding="utf-8",
    )
    source = (DESKTOP / "xfce.sh").read_text(encoding="utf-8")
    assert LIB_SOURCE in source
    script = tmp_path / "xfce.sh"
    script.write_text(source.replace(LIB_SOURCE, f"source {stub}"), encoding="utf-8")
    subprocess.run(["bash", str(script), "base"], check=True, capture_output=True)

    # The image has a command for each installed package of the same name;
    # orca's command is /usr/bin/orca.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in record.read_text(encoding="utf-8").split():
        exe = bindir / name
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)

    helper = re.search(r"^require_screen_reader\(\) \{\n.*?^\}\n", CONTRACT, re.DOTALL | re.MULTILINE)
    assert helper, "require_screen_reader is not defined in verify-desktop-experience.sh"
    result = subprocess.run(
        ["/bin/bash", "-c", "waive() { echo WAIVED; }\n" + helper.group(0) + "require_screen_reader\n"],
        check=False,
        env={"PATH": str(bindir), "TUNAOS_PORTAGE_DB": str(tmp_path / "no-portage")},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "WAIVED" not in result.stdout
