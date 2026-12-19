"""tunaOS#5328: a first boot must not remove the display manager.

hummingbird:cosmic booted its live session to a text login on both lanes
(image-installer run 46932486281): `systemctl is-active display-manager` was
`inactive`, medium-live-setup.service failed, and the branding contract said
"no display-manager.service alias". The published image has
display-manager.service -> cosmic-greeter.service, but the live boot is a first
boot, and the Hummingbird base presets end with `disable *`.
50-tunaos-hummingbird.preset named gdm only, so `systemctl preset-all` in
ghcr.io/tuna-os/hummingbird:cosmic printed:

    Removed '/etc/systemd/system/display-manager.service'.

Two fixes: the Hummingbird preset names cosmic-greeter.service, and the medium
writes a preset that enables whatever unit display-manager.service points at
(installer-medium/live-dm-preset.sh), for the live boot and the installed copy.

Falsification: behavioural for the script on scratch roots (no preset, or one
that names another unit, fails the test). Structural for the Hummingbird preset
and the Containerfile.live wiring: remove the preset line or the RUN, and the
matching test fails.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/live-dm-preset.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"
HB_PRESET = ROOT / "system_files_overrides/hummingbird/usr/lib/systemd/system-preset/50-tunaos-hummingbird.preset"
TOML = ROOT / "tunaos.toml"
OUT = "usr/lib/systemd/system-preset/10-medium-display-manager.preset"


def _image(tmp_path: Path, unit: str | None, installed: bool = True) -> Path:
    root = tmp_path / "root"
    (root / "etc/systemd/system").mkdir(parents=True)
    (root / "usr/lib/systemd/system").mkdir(parents=True)
    if unit:
        if installed:
            (root / "usr/lib/systemd/system" / unit).write_text("[Unit]\n")
        (root / "etc/systemd/system/display-manager.service").symlink_to(f"/usr/lib/systemd/system/{unit}")
    return root


def _run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "PRESET_ROOT": str(root)},
    )


def _enabled(path: Path) -> set[str]:
    return {
        line.split()[1] for line in path.read_text().splitlines() if line.strip() and line.split()[0] == "enable"
    }


@pytest.mark.parametrize("unit", ["cosmic-greeter.service", "gdm.service", "lightdm.service", "greetd.service"])
def test_the_aliased_display_manager_gets_an_enable_preset(tmp_path: Path, unit: str) -> None:
    root = _image(tmp_path, unit)
    assert _run(root).returncode == 0
    assert _enabled(root / OUT) == {unit}


def test_the_preset_sorts_before_the_base_catch_all() -> None:
    """The first preset file that names a unit wins; the base ends with 99-*."""
    assert int(Path(OUT).name.split("-", 1)[0]) < 50


def test_no_alias_writes_nothing(tmp_path: Path) -> None:
    root = _image(tmp_path, None)
    assert _run(root).returncode == 0
    assert not (root / OUT).exists()


def test_an_alias_to_a_missing_unit_fails(tmp_path: Path) -> None:
    root = _image(tmp_path, "cosmic-greeter.service", installed=False)
    assert _run(root).returncode != 0


def _code(path: Path) -> str:
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def test_containerfile_runs_the_script() -> None:
    code = _code(LIVE)
    copy = re.search(r"^COPY live-dm-preset\.sh (\S+)$", code, re.M)
    assert copy, "Containerfile.live does not copy live-dm-preset.sh"
    assert re.search(r"^RUN .*\bsh " + re.escape(copy.group(1)) + r"\b", code[copy.end() :], re.M)


def test_hummingbird_presets_enable_its_cosmic_display_manager() -> None:
    import tomllib

    dm = tomllib.loads(TOML.read_text())["desktops"]["cosmic"]["packages"]["hummingbird"]["display_manager"]
    assert f"{dm}.service" in _enabled(HB_PRESET)
