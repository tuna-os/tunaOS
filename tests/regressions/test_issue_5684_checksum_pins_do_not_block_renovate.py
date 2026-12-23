"""tunaOS#5684: one stale checksum kept Renovate's combined PR red for 12 days.

Renovate raised `uupd` and could not change the sha256 next to it, so every
image build of the combined PR failed. Each download with a checksum now has its
own PR, and a workflow adds the new checksums to that branch.

Falsification: remove a download from the rule in renovate.json, change the
branch prefix in one of the two files, drop a Pin, or ignore --bumped-since or a
failed --origin check in check-download-checksums.py, and a test fails.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("cdc_5684", ROOT / "scripts/check-download-checksums.py")
cdc = importlib.util.module_from_spec(_spec)
sys.modules["cdc_5684"] = cdc
_spec.loader.exec_module(cdc)

RULES = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))["packageRules"]
MARKER = re.compile(r"#\s*renovate:\s*datasource=\S+\s+depName=(\S+)")
OLD, NEW = "a" * 64, "b" * 64


def _dep_of(pin) -> str:
    """The depName in the last Renovate marker above the pinned version."""
    text = (ROOT / pin.version_file).read_text(encoding="utf-8")
    version = re.search(pin.version_re, text, re.MULTILINE)
    return MARKER.findall(text[: version.start(1)])[-1]


def _settings(dep: str) -> dict:
    settings = {"groupName": "all non-major dependencies"}
    for rule in RULES:
        if dep in rule.get("matchDepNames", []) + rule.get("matchPackageNames", []):
            settings.update(rule)
    return settings


def _workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/renovate-checksum-pins.yml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("pin", cdc.PINS, ids=lambda pin: pin.name)
def test_a_download_with_a_checksum_has_its_own_branch(pin) -> None:
    settings = _settings(_dep_of(pin))
    assert settings["groupName"] is None
    assert settings["automerge"] is False
    branch = f"renovate/{settings['additionalBranchPrefix']}some-download-1.x"
    # PyYAML reads the key `on` as True.
    assert any(fnmatch.fnmatch(branch, glob) for glob in _workflow()[True]["push"]["branches"])


def test_the_tool_knows_every_checksum_that_a_renovate_bump_makes_stale() -> None:
    # The files in which renovate.json's regex managers look for a marker.
    globs = ["image-versions.yaml", "build_scripts/**/*.sh", "scripts/**/*.sh", "toolchain/Containerfile.*",
             "icefish/pkgs/*.nix"]
    for path in sorted(p for glob in globs for p in ROOT.glob(glob)):
        name, text = str(path.relative_to(ROOT)), path.read_text(encoding="utf-8")
        if not MARKER.search(text):
            continue
        known = {
            cdc.find_checksum(pin, arch)[1] for pin in cdc.PINS if pin.checksum_file == name for arch in pin.arches
        }
        pinned = re.findall(r'(?<![:0-9a-f])[0-9a-f]{64}(?![0-9a-f])', re.sub(r"(?m)^\s*#.*$", "", text))
        assert set(pinned) == known, name


def test_the_commit_of_the_workflow_does_not_stop_renovate() -> None:
    config = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
    push = next(s["run"] for s in _workflow()["jobs"]["checksums"]["steps"] if "git commit" in s.get("run", ""))
    email = re.search(r'user\.email "([^"]+)"', push).group(1)
    assert email in config["gitIgnoredAuthors"]


@pytest.mark.parametrize("dep", ["bootc-dev/bootc", "tuna-os/fisherman", "canonical/ubuntu-core-desktop"])
def test_an_update_that_cannot_pass_or_merge_alone_is_not_in_the_combined_pr(dep: str) -> None:
    settings = _settings(dep)
    assert settings["groupName"] != "all non-major dependencies"
    assert settings["automerge"] is False


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository that pins v1 with checksum OLD, and a release with NEW."""
    pin = cdc.Pin(
        name="tool", version_file="pins", version_re=r"^version (\S+)", checksum_file="pins",
        checksum_re=r"^{arch} ([0-9a-f]{{64}})",
        checksums_url="https://github.com/o/tool/releases/download/{version}/sums", asset="tool", arches=("amd64",),
        origin="release-attestation",
    )
    (tmp_path / "pins").write_text(f"version v1\namd64 {OLD}\n")
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "v1"]):
        subprocess.run([*git, *args], check=True)
    monkeypatch.setattr(cdc, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(cdc, "PINS", [pin])
    monkeypatch.setattr(cdc, "fetch_published", lambda *_: {"tool": NEW})
    monkeypatch.setattr(sys, "argv", ["x", "--fix", "--origin", "--bumped-since", "HEAD"])
    return tmp_path / "pins"


def _signed(monkeypatch, digest: str) -> None:
    subject = [{"name": "tool", "digest": {"sha256": digest}}]
    monkeypatch.setattr(cdc, "gh", lambda *_: json.dumps(
        {"verificationResult": {"statement": {"subject": subject}}}))


def test_a_new_version_gets_its_signed_checksum(repo, monkeypatch) -> None:
    repo.write_text(f"version v2\namd64 {OLD}\n")
    _signed(monkeypatch, NEW)
    assert cdc.main() == 0
    assert repo.read_text() == f"version v2\namd64 {NEW}\n"


def test_a_release_that_was_published_again_is_refused(repo, monkeypatch) -> None:
    _signed(monkeypatch, NEW)
    assert cdc.main() == 1
    assert OLD in repo.read_text()


def test_a_checksum_that_the_signature_does_not_cover_is_refused(repo, monkeypatch) -> None:
    repo.write_text(f"version v2\namd64 {OLD}\n")
    _signed(monkeypatch, "c" * 64)
    assert cdc.main() == 1
    assert OLD in repo.read_text()


def test_a_failed_signature_check_is_refused(repo, monkeypatch) -> None:
    def refuse(*args):
        raise subprocess.CalledProcessError(1, args, stderr="no attestation found")

    repo.write_text(f"version v2\namd64 {OLD}\n")
    monkeypatch.setattr(cdc, "gh", refuse)
    assert cdc.main() == 1
    assert OLD in repo.read_text()


def test_a_file_from_an_unsigned_commit_is_refused(monkeypatch) -> None:
    pin = next(p for p in cdc.PINS if p.name == "uupd-units")
    commit = {"sha": "0" * 40, "commit": {"verification": {"verified": False}}}
    monkeypatch.setattr(cdc, "fetch", lambda *_: json.dumps(commit).encode())
    with pytest.raises(SystemExit, match="no valid signature"):
        cdc.fetch_published(pin, "v1", "uupd.service")
