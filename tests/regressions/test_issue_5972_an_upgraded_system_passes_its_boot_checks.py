"""tunaOS#5972: an upgraded system must not fail its boot checks for ever.

An installed yellowfin:gnome, upgraded from the 2026-11-07 image to the
2026-12-19 one, failed tunaos-branding-contract.service on every boot
(`failed=boot.efi,flatpak.remotes`), and mcelog.service failed on AMD.

flatpak copies a file from /etc/flatpak/remotes.d into its configuration one
time and never removes the remote. Measured with flatpak 1.19: after an upgrade
that drops tuna-os.flatpakrepo and adds flatpark.flatpakrepo, `flatpak remotes`
lists flathub, flatpark and tuna-os. The boot.efi cases are in
tests/bats/test_branding_runtime.bats.

Falsification: behavioural for the script, with a stub flatpak. Delete the URL
comparison, the installed-apps test or the expected-remotes test, and the
matching case fails. Structural for the unit link and the preset line.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "system_files"
SCRIPT = FILES / "usr/libexec/tunaos/retire-flatpak-remotes"
UNITS = FILES / "usr/lib/systemd/system"
UNIT = "tunaos-retire-flatpak-remotes.service"
PRESET = FILES / "usr/lib/systemd/system-preset/50-tunaos.preset"

FLATHUB = "flathub\thttps://dl.flathub.org/repo/\n"
FLATPARK = "flatpark\thttps://dl.flatpark.org/\n"
TUNA = "tuna-os\toci+https://tunaos.org/flatpak\n"


def run(tmp_path: Path, remotes: str, expected: str = FLATHUB + FLATPARK, installed: str = "") -> list[str]:
    """Run the script; return the remotes that it deleted."""
    (tmp_path / "remotes").write_text(remotes)
    (tmp_path / "installed").write_text(installed)
    (tmp_path / "expected").write_text(expected)
    deleted = tmp_path / "deleted"
    stub = tmp_path / "bin/flatpak"
    stub.parent.mkdir()
    stub.write_text(
        "#!/bin/bash\n"
        'case "$1" in\n'
        f'remotes) cat {tmp_path}/remotes ;;\n'
        f'list) cat {tmp_path}/installed ;;\n'
        f'remote-delete) echo "${{@: -1}}" >>{deleted} ;;\n'
        "*) exit 1 ;;\n"
        "esac\n"
    )
    stub.chmod(0o755)
    subprocess.run(
        ["bash", str(SCRIPT)],
        check=True,
        capture_output=True,
        env=os.environ
        | {"PATH": f"{stub.parent}:{os.environ['PATH']}", "TUNAOS_EXPECTED_REMOTES": str(tmp_path / "expected")},
    )
    return deleted.read_text().split() if deleted.exists() else []


def test_the_retired_remote_goes_and_the_others_stay(tmp_path):
    assert run(tmp_path, FLATHUB + FLATPARK + TUNA + "mine\thttps://example.org/repo\n") == ["tuna-os"]


@pytest.mark.parametrize(
    "case",
    [
        {"remotes": FLATHUB + "tuna-os\thttps://example.org/repo\n"},
        {"remotes": FLATHUB + TUNA, "expected": FLATHUB + TUNA},
        {"remotes": FLATHUB + TUNA, "installed": "tuna-os\torg.tunaos.letters/x86_64/master\n"},
    ],
    ids=["another URL under the same name", "a fork that ships it", "an app is installed from it"],
)
def test_a_remote_in_use_stays(tmp_path, case):
    assert run(tmp_path, **case) == []


def test_the_unit_runs_on_an_upgraded_system() -> None:
    """Presets run only on a first boot, so the link must be in /usr."""
    link = UNITS / "multi-user.target.wants" / UNIT
    assert link.is_symlink()
    assert link.resolve() == (UNITS / UNIT).resolve()
    text = (UNITS / UNIT).read_text()
    before = next(line for line in text.splitlines() if line.startswith("Before="))
    assert "tunaos-branding-contract.service" in before
    assert "ExecStart=/usr/libexec/tunaos/retire-flatpak-remotes\n" in text
    assert os.access(SCRIPT, os.X_OK)


def test_the_presets_keep_mcelog_off() -> None:
    lines = PRESET.read_text().splitlines()
    assert "disable mcelog.service" in lines
