"""The sibling signature gate reads the config and names the right workflow (#5125)."""
from __future__ import annotations

import os
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify-sibling-signature.sh"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), *args], capture_output=True, text=True, check=False,
        # The repository an in-tree sibling's workflow runs in. Fixed here:
        # another test module sets a lowercase one for the whole process.
        env={**os.environ, "GITHUB_REPOSITORY": "tuna-os/tunaOS"},
    )


def published() -> dict[str, dict]:
    data = tomllib.loads((ROOT / "tunaos.toml").read_text())
    return {
        s["id"]: s
        for s in data["sibling_images"]
        if s.get("image") and s.get("workflow")
    }


def test_every_published_sibling_is_checked_against_its_own_workflow():
    result = run("--list")
    assert result.returncode == 0, result.stderr
    rows = {line.split()[0]: line.split() for line in result.stdout.splitlines()}
    assert set(rows) == set(published())
    for sid, sibling in published().items():
        _, ref, identity = rows[sid]
        tag = sibling["desktops"][0].lower() if sibling.get("tag_per_desktop") else sibling.get("installer_tag", "latest")
        assert ref == f"{sibling['image']}:{tag}"
        # An in-tree sibling (`path`) is signed by a workflow of this repository.
        repo = sibling.get("repo", "tuna-os/tunaOS")
        assert re.escape(repo.split("/")[1]) in identity
        assert re.escape(sibling["workflow"]) in identity


def test_unpublished_sibling_is_skipped_and_unknown_id_fails():
    skipped = run("--list", "athens")
    assert skipped.returncode == 1
    assert "unpublished" in skipped.stderr
    unknown = run("--list", "no-such-sibling")
    assert unknown.returncode != 0
    assert "unknown sibling id" in unknown.stderr
