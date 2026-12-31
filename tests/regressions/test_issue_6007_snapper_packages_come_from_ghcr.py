"""tunaOS#6007: Snapper reads the project's apt packages from GHCR.

repo.tunaos.org lost its DNS record on 2026-12-19. The image builds map its
URLs to a local shim over GHCR; snapper/ci.sh used them as they stand in
tunaos.toml, so the tuna and pantheon session snaps stopped with "curl: (6)
Could not resolve host: repo.tunaos.org" (run 50970512346).

The test runs ci.sh's own project_apt_repo on a copy of each recipe that
names the project's repository. A stub curl records what is fetched and
serves the committed key.

Falsification: behavioural. Without the tunaos_repo_url calls in
project_apt_repo, the recorded fetch and the generated recipe both name
repo.tunaos.org, and each parametrized case fails.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KEY = ROOT / "experiences/tuna/tideforge-public.gpg"
SHIM = "http://127.0.0.1:8735/"
RECIPES = [
    p
    for p in sorted((ROOT / "snapper/snaps").glob("*/snap/snapcraft.yaml"))
    if "@PROJECT_APT_URI@" in p.read_text()
]

# Records every URL. The shim's health check succeeds; -o gets the key.
CURL = """#!/bin/sh
out=
while [ $# -gt 0 ]; do
	case "$1" in
	-o) out="$2"; shift ;;
	http*) echo "$1" >>"$CURL_LOG" ;;
	esac
	shift
done
[ -z "$out" ] || cp "$KEY" "$out"
"""


def test_a_recipe_uses_the_project_repository():
    assert RECIPES


@pytest.mark.parametrize("recipe", RECIPES, ids=lambda p: p.parts[-3])
def test_the_recipe_and_the_key_come_from_the_shim(recipe, tmp_path):
    snap = tmp_path / "snap"
    shutil.copytree(recipe.parent, snap)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "curl").write_text(CURL)
    (bindir / "curl").chmod(0o755)
    gnupg = tmp_path / "gnupg"
    gnupg.mkdir(mode=0o700)
    log = tmp_path / "curl.log"
    done = subprocess.run(
        ["bash", str(ROOT / "snapper/ci.sh"), "project_apt_repo", str(snap)],
        capture_output=True,
        text=True,
        check=False,
        env={
            **os.environ,
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "KEY": str(KEY),
            "WORK": str(tmp_path / "work"),
            "EVIDENCE": str(tmp_path / "evidence"),
            "GNUPGHOME": str(gnupg),
            "DESKTOP": "tuna",
        },
    )
    assert done.returncode == 0, done.stderr
    urls = log.read_text().split()
    assert SHIM + "tideforge/ubuntu/tideforge.gpg" in urls
    assert all(u.startswith(SHIM) for u in urls), urls
    text = (snap / "snapcraft.yaml").read_text()
    assert "repo.tunaos.org" not in text and "@PROJECT_APT" not in text
    assert re.search(rf'url: "{re.escape(SHIM)}tideforge/ubuntu"', text)
    assert list((snap / "keys").glob("*.asc"))
