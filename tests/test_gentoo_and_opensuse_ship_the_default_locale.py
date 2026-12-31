"""guppy and sailfin must ship LANG=en_US.UTF-8 as the system default.

Without /etc/locale.conf an XFCE install that sends no locale boots C.UTF-8,
while the live session ran en_US.UTF-8 (tunaOS#6518, image-installer run
52766345781).
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build_scripts" / "default-locale.sh"


def stages(containerfile: str) -> dict[str, str]:
    text = (ROOT / containerfile).read_text(encoding="utf-8")
    parts = re.split(r"(?m)^FROM \S+ AS (\S+)\n", text)
    return dict(zip(parts[1::2], parts[2::2]))


# The two stages every published flavor of these bases is built from.
@pytest.mark.parametrize("containerfile", ["Containerfile.gentoo", "Containerfile.opensuse"])
@pytest.mark.parametrize("stage", ["base-no-de", "desktop"])
def test_final_stages_set_the_default_locale(containerfile: str, stage: str):
    body = stages(containerfile)[stage]
    runs = [m.start() for m in re.finditer(r"/run/context/build_scripts/default-locale\.sh", body)]
    assert runs, f"{containerfile} stage {stage} never runs default-locale.sh"
    # A later package install could rebuild the locale archive.
    assert "install-desktop.sh" not in body[runs[-1]:]


def run_script(tmp_path: pathlib.Path, listed: str, localedef_adds: bool):
    """Run the script against fake `locale` and `localedef` commands."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    archive = tmp_path / "archive"
    archive.write_text(listed)
    (bindir / "locale").write_text(f'#!/bin/sh\ncat "{archive}"\n')
    add = f'echo en_US.utf8 >>"{archive}"\n' if localedef_adds else ""
    (bindir / "localedef").write_text(f'#!/bin/sh\necho "$@" >>"{tmp_path}/calls"\n{add}')
    for f in bindir.iterdir():
        f.chmod(0o755)
    (tmp_path / "etc").mkdir()
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "ROOT": str(tmp_path)}
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)


def test_a_missing_locale_is_generated_and_made_the_default(tmp_path):
    result = run_script(tmp_path, "C\nC.utf8\nPOSIX\n", localedef_adds=True)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "calls").read_text().split() == ["-i", "en_US", "-f", "UTF-8", "en_US.UTF-8"]
    assert (tmp_path / "etc" / "locale.conf").read_text() == "LANG=en_US.UTF-8\n"


@pytest.mark.parametrize("name", ["en_US.utf8", "en_US.UTF-8"])
def test_a_present_locale_is_not_generated_again(tmp_path, name):
    result = run_script(tmp_path, f"C\n{name}\n", localedef_adds=False)
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "calls").exists()
    assert (tmp_path / "etc" / "locale.conf").read_text() == "LANG=en_US.UTF-8\n"


def test_the_build_fails_when_the_locale_is_still_absent(tmp_path):
    result = run_script(tmp_path, "C\nC.utf8\nPOSIX\n", localedef_adds=False)
    assert result.returncode != 0
    assert "en_US.UTF-8" in result.stderr
