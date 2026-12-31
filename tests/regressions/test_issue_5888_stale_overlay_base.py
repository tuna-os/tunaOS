"""An overlay bound to a republished base is rebuilt (#5888).

live-overlay:guppy-gnome stayed bound to an older guppy:gnome manifest, and the
browser builder refused it: "live overlay base digest mismatch".

Falsification: on the unfixed tree the stale check compares only the installer
pin, so an overlay bound to another base is not selected.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_stale_live_overlays_are_rebuilt import (  # noqa: E402
    BASES, GNOME_AMD, GNOME_ARM, KDE_AMD, WORKFLOW, base_index, cells, digest, row, run)

CURRENT = {"skipjack-gnome amd64": GNOME_AMD, "skipjack-kde amd64": KDE_AMD}
OLD = digest("9")


@pytest.mark.parametrize("bound", [OLD, None])
def test_an_overlay_bound_to_another_base_or_none_is_rebuilt(tmp_path, bound):
    result = run(tmp_path, [row("gnome"), row("kde")],
                 CURRENT | {"skipjack-gnome amd64": [GNOME_AMD, bound]})
    assert cells(result) == [("gnome", "linux/amd64")]


def test_an_overlay_bound_to_the_current_base_is_skipped(tmp_path):
    assert cells(run(tmp_path, [row("gnome"), row("kde")], CURRENT)) == []


def test_one_drifted_platform_rebuilds_the_whole_cell(tmp_path):
    result = run(tmp_path, [row("gnome"), row("gnome", "arm64")], {
        "skipjack-gnome amd64": GNOME_AMD, "skipjack-gnome arm64": [GNOME_ARM, BASES["amd64"]]})
    assert cells(result) == [("gnome", "linux/amd64"), ("gnome", "linux/arm64")]


@pytest.mark.parametrize("answer", ["error: manifest unknown", "error: timeout", "{}"])
def test_a_base_without_an_index_is_reported_not_rebuilt(tmp_path, answer):
    result = run(tmp_path, [row("gnome"), row("kde")], CURRENT, {"skipjack:gnome": answer})
    assert cells(result) == []
    assert "::warning::skipjack:gnome [linux/amd64]" in result.stderr


def test_unreadable_bases_fail(tmp_path):
    """Otherwise an outage reads as "nothing has drifted"."""
    result = run(tmp_path, [row("gnome")], CURRENT, {"skipjack:gnome": "error: timeout"})
    assert result.returncode == 1


def test_a_moved_base_and_a_new_pin_in_one_cell_need_one_rebuild(tmp_path):
    result = run(tmp_path, [row("gnome")], {"skipjack-gnome amd64": [None, OLD]},
                 {"skipjack:gnome": base_index()})
    assert cells(result) == [("gnome", "linux/amd64")]


def test_the_workflow_compares_on_a_schedule():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    weekly, drift = [entry["cron"] for entry in workflow[True]["schedule"]]
    env = next(s for s in workflow["jobs"]["generate-matrix"]["steps"] if s.get("id") == "gen")["env"]
    for expression in (env["ONLY_STALE"], workflow["concurrency"]["group"],
                       workflow["concurrency"]["cancel-in-progress"]):
        assert f"github.event.schedule == '{drift}'" in expression
        assert weekly not in expression
