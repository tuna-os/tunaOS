"""Two Renovate updates merge only after the workflow that proves them passes.

The Icefish flake.lock refresh is proven by Build Icefish (every flavor's VM
tests) and the canonical/ubuntu-core-desktop pin by the Build Snapper boot
gate. Neither workflow is a required check, so Renovate's platform automerge
would merge on the required checks alone. renovate.json therefore holds both
(`automerge: false`) and renovate-gated-automerge.yml arms auto-merge after the
proving workflow succeeds on the PR's head.

Falsification: drop the nix manager or its lockFileMaintenance hold, let the
UCD pin automerge, rename a proving workflow, take flake.lock or the pin file
out of that workflow's pull_request paths, or stop matching the head commit,
and a test below fails.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
SETTINGS = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
RULES = SETTINGS["packageRules"]
GATE_TEXT = (WORKFLOWS / "renovate-gated-automerge.yml").read_text(encoding="utf-8")
GATE = yaml.safe_load(GATE_TEXT)
UCD = "canonical/ubuntu-core-desktop"
PIN_SITES = ("build-snapper.yml", "ubuntu-core-desktop-image.yml")


def _on(document: dict) -> dict:
    return document.get("on", document.get(True))


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _ucd_manager() -> dict:
    found = [m for m in SETTINGS["customManagers"] if "git-refs" in "".join(m["matchStrings"])
             and any("build-snapper" in p for p in m["managerFilePatterns"])]
    assert len(found) == 1
    return found[0]


def test_the_flake_lock_is_maintained_and_held_for_the_gate() -> None:
    assert SETTINGS["nix"]["enabled"] is True
    (lock,) = [r for r in RULES if r.get("matchManagers") == ["nix"]
               and r.get("matchUpdateTypes") == ["lockFileMaintenance"]]
    assert lock["automerge"] is False
    assert "schedule" not in lock, "the preset's weekly lock-file schedule applies"
    (inputs,) = [r for r in RULES if r.get("matchManagers") == ["nix"] and r.get("enabled") is False]
    assert "lockFileMaintenance" not in inputs["matchUpdateTypes"]
    assert "digest" in inputs["matchUpdateTypes"]


def test_the_ucd_pin_is_tracked_at_both_sites() -> None:
    manager = _ucd_manager()
    pattern = re.compile(manager["matchStrings"][0].replace("(?<", "(?P<"))
    for site in PIN_SITES:
        assert any(re.search(p.strip("/"), f".github/workflows/{site}") for p in manager["managerFilePatterns"])
        matches = [m.groupdict() for m in pattern.finditer((WORKFLOWS / site).read_text(encoding="utf-8"))]
        assert len(matches) == 1, site
        assert matches[0]["depName"] == UCD
        assert re.fullmatch(r"[0-9a-f]{40}", matches[0]["currentDigest"])


def test_the_ucd_pin_never_automerges_on_its_own() -> None:
    (rule,) = [r for r in RULES if r.get("matchDepNames") == [UCD]]
    assert rule["automerge"] is False
    blanket = next(i for i, r in enumerate(RULES) if r.get("automerge") is True and "digest" in r.get("matchUpdateTypes", []))
    assert RULES.index(rule) > blanket, "a later rule wins; the hold must follow the blanket automerge"


def test_the_gate_listens_to_the_proving_workflows_by_their_names() -> None:
    names = set(_on(GATE)["workflow_run"]["workflows"])
    actual = {_workflow(f)["name"] for f in ("build-icefish.yml", "build-snapper.yml")}
    assert names == actual


def test_the_proving_workflows_run_on_the_pull_requests_they_gate() -> None:
    assert "flake.lock" in _on(_workflow("build-icefish.yml"))["pull_request"]["paths"]
    assert ".github/workflows/build-snapper.yml" in _on(_workflow("build-snapper.yml"))["pull_request"]["paths"]


def test_the_gate_arms_only_the_tested_head_and_disarms_on_a_push() -> None:
    arm = GATE["jobs"]["arm"]
    assert "conclusion == 'success'" in arm["if"]
    assert "head_repository.full_name == github.repository" in arm["if"]
    script = "\n".join(step.get("run", "") for step in arm["steps"])
    assert "--match-head-commit" in script
    assert "app/renovate" in script
    disarm = GATE["jobs"]["disarm"]
    assert "--disable-auto" in "\n".join(step.get("run", "") for step in disarm["steps"])
    assert "pull_request" not in _on(GATE), "a fork PR must not reach a job with a write token"
    branches = set(_on(GATE)["push"]["branches"])
    assert len(branches) == 2
    for branch in branches:
        assert branch in arm["if"], "arm and disarm act on the same branches"


def test_the_gated_branches_are_the_ones_renovate_opens() -> None:
    branches = set(_on(GATE)["push"]["branches"])
    (lock,) = [r for r in RULES if r.get("matchUpdateTypes") == ["lockFileMaintenance"]]
    assert f"renovate/{lock['branchTopic']}" in branches
    # Renovate's default branch for a digest update: <depNameSanitized>-digest.
    assert "renovate/" + UCD.replace("/", "-") + "-digest" in branches


def test_the_gate_never_checks_out_code() -> None:
    assert "actions/checkout" not in GATE_TEXT
    assert "download-artifact" not in GATE_TEXT
