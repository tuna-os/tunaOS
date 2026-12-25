"""The LUKS workflow uploads only allowlisted evidence (#3475)."""

from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = yaml.safe_load(
    (ROOT / "tests" / "luks-evidence-upload-allowlist.yaml").read_text()
)
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/luks-e2e.yml").read_text())

SAFE_SUFFIXES = (".log", ".png", ".ppm", ".json", ".txt", ".webm", ".webp")

# What scripts/iso-e2e.sh leaves next to the evidence, and other things that
# must never be uploaded.
FORBIDDEN_FILES = (
    "luks-out/install-disk.qcow2",
    "luks-out/scratch-disk.qcow2",
    "luks-out/swap-disk.qcow2",
    "luks-out/disk.raw",
    "luks-out/tunaos.iso",
    "luks-out/UEFI_VARS.fd",
    "luks-out/swtpm/tpm2-00.permall",
    "luks-out/vsock-ssh-key",
    "luks-out/signing.key",
    "luks-out/signing.pem",
    "luks-out/e2e-recipe.json",
)


def matches(pattern: str, path: str) -> bool:
    """Segment by segment, as the upload glob does: * stays in one segment."""
    want, have = pattern.split("/"), path.split("/")
    return len(want) == len(have) and all(map(fnmatch.fnmatchcase, have, want))


def refusal(pattern: str) -> str | None:
    """Why a path pattern is unsafe to upload, or None."""
    if "**" in pattern or pattern.startswith("!"):
        return "recursive or negated pattern"
    if not pattern.endswith(SAFE_SUFFIXES):
        return "a directory, or not a known evidence file type"
    hits = [path for path in FORBIDDEN_FILES if matches(pattern, path)]
    return f"picks up {hits}" if hits else None


def uploaded_paths() -> list[str]:
    steps = [
        step
        for job in WORKFLOW["jobs"].values()
        for step in job.get("steps", [])
        if step.get("name") == "Upload LUKS evidence"
    ]
    assert len(steps) == 1
    lines = (line.strip() for line in steps[0]["with"]["path"].splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def test_every_uploaded_path_is_allowlisted():
    allowed = set(ALLOWLIST["paths"]) | set(ALLOWLIST["directories"])
    assert set(uploaded_paths()) - allowed == set()


def test_the_allowlist_holds_nothing_the_step_does_not_upload():
    allowed = set(ALLOWLIST["paths"]) | set(ALLOWLIST["directories"])
    assert allowed - set(uploaded_paths()) == set()


def test_no_uploaded_path_can_pick_up_a_forbidden_file():
    directories = set(ALLOWLIST["directories"])
    assert {p: refusal(p) for p in uploaded_paths()
            if p not in directories and refusal(p)} == {}


def test_the_only_directory_is_the_evidence_bundle():
    assert list(ALLOWLIST["directories"]) == [
        "evidence/${{ matrix.variant }}/${{ matrix.flavor }}/amd64/"
    ]


@pytest.mark.parametrize(
    "pattern",
    [
        "luks-out/",
        "luks-out",
        "luks-out/*",
        "luks-out/**/*.log",
        "luks-out/*.*",
        "luks-out/*.qcow2",
        "luks-out/*.iso",
        "luks-out/*.fd",
        "luks-out/swtpm/*",
        "luks-out/*-key",
        "luks-out/signing.key",
        "luks-out/*.json",
    ],
)
def test_unsafe_patterns_are_refused(pattern):
    assert refusal(pattern)


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_the_evidence_bundle_does_not_copy_forbidden_files(tmp_path):
    run = tmp_path / "luks-out"
    for path in FORBIDDEN_FILES + ("luks-out/serial.log", "luks-out/10-ready.png"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x")
    env = {**os.environ, "EVIDENCE_ROOT": str(tmp_path / "evidence"),
           "EVIDENCE_ARCH": "amd64"}
    subprocess.run(
        ["bash", str(ROOT / "scripts/evidence-bundle.sh"), "marlin:gnome",
         "install", str(run)],
        check=True, env=env, capture_output=True,
    )
    bundle = tmp_path / "evidence/marlin/gnome/amd64"
    assert sorted(p.name for p in bundle.iterdir()) == [
        "10-ready.png", "boot.log", "install-result.json", "metadata.json"
    ]
