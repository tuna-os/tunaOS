"""#6221: the Flatpak bake leaves out an app the remote does not publish for aarch64.

image-installer run 51992376727 stopped at "Nothing matches org.tunaos.letters in
remote flatpark": FlatPark has no aarch64 build. On a non-x86_64 build the bake
skips such an app and hands its ID to check-flatpak-medium.py as --absent; on
x86_64 every declared ref stays mandatory.

Falsification: behavioural — install-apps.sh runs against a stub flatpak. Without
the skip, the aarch64 case fails on the install; with the arch gate inverted or
removed, the x86_64 case skips instead of failing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

LIB = Path(__file__).resolve().parents[2] / "installer-medium/flatpak/install-apps.sh"

# remote-info and install both fail for the missing app; every call is logged.
STUB = """#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
case "$1 $*" in
  *org.example.Missing*) exit 1 ;;
esac
exit 0
"""

APPS = "org.example.Present stable flatpark\norg.example.Missing stable flatpark\n"


def bake(tmp_path: Path, arch: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    stub = tmp_path / "flatpak"
    stub.write_text(STUB)
    stub.chmod(0o755)
    log = tmp_path / "calls.log"
    log.write_text("")
    script = f"""set -euo pipefail
source {LIB}
REMOTE=flathub
session=()
bake_install_apps {arch}
bake_absent_args
echo "absent=${{absent[*]-}}"
"""
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "STUB_LOG": str(log)}
    proc = subprocess.run(
        ["bash", "-c", script], input=APPS, env=env, capture_output=True, text=True
    )
    return proc, log.read_text().splitlines()


def test_non_x86_64_skips_an_unpublished_app_and_reports_it_absent(tmp_path):
    proc, calls = bake(tmp_path, "aarch64")
    assert proc.returncode == 0, proc.stderr
    assert "::warning::" in proc.stdout
    assert "org.example.Missing" in proc.stdout
    assert "absent=--absent org.example.Missing" in proc.stdout
    installs = [c for c in calls if c.startswith("install")]
    assert len(installs) == 1 and "org.example.Present" in installs[0]


def test_x86_64_fails_on_a_missing_ref_without_probing(tmp_path):
    proc, calls = bake(tmp_path, "x86_64")
    assert proc.returncode != 0
    assert not any(c.startswith("remote-info") for c in calls)
    assert "absent=" not in proc.stdout
