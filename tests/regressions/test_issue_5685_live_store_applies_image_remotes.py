"""tunaOS#5685 follow-up: the live store applies the image's remotes.d at build time.

tromso:kde ships FlatPark in /usr/share/flatpak/remotes.d. Its live session's
clock reads 2011-11-11, so the image's flatpak, adding FlatPark at its first
command, could not import the 2026 key ("created 5334 days in the future"),
and every flatpak command stopped at "GPG: Unable to export keys: GPGME: No
data". #5685 applied the file to the store bake-flatpaks.sh fills, but run
48735225295 showed the live session reads the live image's own
/var/lib/flatpak (the frontend's store, with xa.pinned and no FlatPark), so
the installer still never started. Containerfile.live now runs
installer-medium/live-flatpak-remotes.sh on the cell base.

Falsification: behavioural for the script, with a stub flatpak on PATH: with a
system store it must run `flatpak remotes --system`, and with no store or no
flatpak it must run nothing and exit 0. Structural for the wiring: remove the
COPY of the script, or its RUN, from the last stage of Containerfile.live and
the wiring test fails.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/live-flatpak-remotes.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"


def _run(tmp_path: Path, *, store: bool, flatpak: bool) -> tuple[subprocess.CompletedProcess, Path]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "flatpak.log"
    if flatpak:
        stub = bindir / "flatpak"
        stub.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
        stub.chmod(0o755)
    system = tmp_path / "flatpak-store"
    if store:
        (system / "repo").mkdir(parents=True)
    env = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin", "FLATPAK_SYSTEM_DIR": str(system)}
    result = subprocess.run(
        ["sh", str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )
    return result, log


def test_applies_the_image_remotes_to_the_system_store(tmp_path):
    result, log = _run(tmp_path, store=True, flatpak=True)
    assert result.returncode == 0, result.stderr
    assert log.read_text().split() == ["remotes", "--system", "--show-disabled"]


def test_no_store_changes_nothing(tmp_path):
    result, log = _run(tmp_path, store=False, flatpak=True)
    assert result.returncode == 0, result.stderr
    assert not log.exists()


def test_no_flatpak_changes_nothing(tmp_path):
    result, log = _run(tmp_path, store=True, flatpak=False)
    assert result.returncode == 0, result.stderr
    assert not log.exists()


def test_containerfile_live_runs_it_on_the_cell_base():
    last_stage = LIVE.read_text().rsplit("\nFROM ", 1)[1]
    assert re.search(
        r"^COPY live-flatpak-remotes\.sh (\S+)\nRUN sh \1 && rm -f \1$",
        last_stage,
        flags=re.MULTILINE,
    ), "Containerfile.live must run live-flatpak-remotes.sh in its last stage"
