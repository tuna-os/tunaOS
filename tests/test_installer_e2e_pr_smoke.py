"""Image installer e2e: PRs run one canary cell, main and nightly run the full matrix (#5893)."""
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github/workflows/image-installer.yml"


def _doc():
    d = yaml.safe_load(WF.read_text())
    d["on"] = d.get("on", d.get(True))
    return d


def test_push_to_main_runs_the_full_matrix_on_installer_paths():
    push = _doc()["on"]["push"]
    assert push["branches"] == ["main"]
    assert "installer-medium/**" in push["paths"]


def test_pr_runs_a_single_canary_and_cancels_superseded_runs():
    d = _doc()
    assert d["on"]["pull_request"]["paths"]
    assert "pull_request" in d["concurrency"]["cancel-in-progress"]
    env = d["jobs"]["resolve"]["steps"][1]["env"]["CELL_FILTER"]
    assert "pull_request' && 'albacore:gnome'" in env
    assert "schedule' && 'grid'" in env


def test_push_never_publishes():
    env = _doc()["jobs"]["e2e"]["env"]["PUBLISH"]
    assert "inputs.publish" in env
