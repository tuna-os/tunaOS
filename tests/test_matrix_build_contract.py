"""The composite scores desktop, omissions and parity from the build's own
Desktop contract job when the daily sweeps read an older image.

The sweeps read the bare tags once a day; a nightly build that promotes after
them leaves those verdicts bound to the previous image, and digest binding
withdraws them. On the 2026-12-06 board, bonito, marlin and sailfin
gnome/kde/xfce and skipjack kde/xfce passed all three sweeps on the previous
night's image and read untested all day. The build's Desktop contract job runs
the same checks on the -candidate Promote publishes; it now records the image
(`tested-digest:`) and a parity measure (`parity:`), and the board uses them.

Falsification: with bind_build_contract() returning before its loop,
test_a_build_verdict_on_the_promoted_image_replaces_a_stale_sweep fails
(checked).
"""

import importlib.util
import re
import sys
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen-matrix-status.py"
_spec = importlib.util.spec_from_file_location("gen_matrix_status_contract", SCRIPT)
gms = importlib.util.module_from_spec(_spec)
sys.modules["gen_matrix_status_contract"] = gms
_spec.loader.exec_module(gms)

NEW = "sha256:" + "a" * 64
OLD = "sha256:" + "b" * 64


def _contract_job(flavor="gnome", digest=NEW, desktop="success", wishlist="success", parity="ok delta=312"):
    steps = [
        {"name": "Pull Candidate Image", "conclusion": "success"},
        {"name": f"tested-digest: amd64={digest}", "conclusion": "success"},
        {"name": "Verify desktop experience", "conclusion": desktop},
        {"name": "Verify package wishlist", "conclusion": wishlist},
    ]
    if parity:
        steps.append({"name": f"parity: {parity}", "conclusion": "success"})
    return {"name": f"🎣-bonito / {flavor} / Desktop contract", "conclusion": "success", "steps": steps}


def test_step_contract_reads_verdicts_and_the_tested_image():
    record = gms.step_contract(_contract_job(desktop="failure", wishlist="success", parity="suspect delta=12"))
    assert record == {
        "digest": {"amd64": NEW},
        "desktop": "failure",
        "no_silent_omissions": "success",
        "parity": "failure",
    }


def test_step_contract_without_a_tested_digest_records_nothing():
    job = _contract_job()
    job["steps"] = [s for s in job["steps"] if not s["name"].startswith("tested-digest")]
    assert gms.step_contract(job) is None


def test_a_skipped_check_is_not_a_verdict():
    record = gms.step_contract(_contract_job(wishlist="skipped", parity=None))
    assert "no_silent_omissions" not in record and "parity" not in record


def _stage(record_digest=NEW, promoted=NEW):
    return {
        "bonito": {
            "promoted": {"gnome": {"amd64": promoted, "arm64": "sha256:" + "c" * 64}},
            "contract": {
                "gnome": {
                    "digest": {"amd64": record_digest},
                    "desktop": "success",
                    "no_silent_omissions": "success",
                    "parity": "success",
                    "date": "2026-12-06",
                    "run_id": "900",
                }
            },
        }
    }


def _sweeps(digest=OLD, verdict="success"):
    contract = {"bonito:gnome": (verdict, "2026-12-05", "100")}
    omissions = {"bonito:gnome": (verdict, "2026-12-05", "100")}
    parity = {"bonito:gnome": (verdict, "2026-12-05", "200")}
    baseline = {"bonito:gnome": {"amd64": digest}}
    # desktop and no_silent_omissions share one map, as generate() builds it.
    tested = {"desktop": baseline, "no_silent_omissions": baseline,
              "parity": {"bonito:gnome": {"amd64": digest}}}
    return contract, omissions, parity, tested


def test_a_build_verdict_on_the_promoted_image_replaces_a_stale_sweep():
    contract, omissions, parity, tested = _sweeps(OLD)
    moved = gms.bind_build_contract(_stage(), contract, omissions, parity, tested)
    assert sorted(moved) == [
        "bonito:gnome desktop", "bonito:gnome no_silent_omissions", "bonito:gnome parity",
    ]
    for results in (contract, omissions, parity):
        assert results["bonito:gnome"] == ("success", "2026-12-06", "900")
    for axis in ("desktop", "no_silent_omissions", "parity"):
        assert tested[axis]["bonito:gnome"] == {"amd64": NEW}


def test_the_composite_scores_the_bound_build_verdicts_as_matching():
    contract, omissions, parity, tested = _sweeps(OLD)
    stage = _stage()
    gms.bind_build_contract(stage, contract, omissions, parity, tested)
    for axis in ("desktop", "no_silent_omissions", "parity"):
        status, _ = gms.matrix_evaluator.digest_binding(
            tested[axis]["bonito:gnome"], stage["bonito"]["promoted"]["gnome"], True
        )
        assert status == gms.matrix_evaluator.DIGEST_MATCH


def test_a_sweep_on_the_promoted_image_stands_even_when_it_failed():
    contract, omissions, parity, tested = _sweeps(NEW, verdict="failure")
    assert gms.bind_build_contract(_stage(), contract, omissions, parity, tested) == []
    assert contract["bonito:gnome"] == ("failure", "2026-12-05", "100")


def test_a_build_that_tested_another_image_is_ignored():
    contract, omissions, parity, tested = _sweeps(OLD)
    stage = _stage(record_digest="sha256:" + "d" * 64)
    assert gms.bind_build_contract(stage, contract, omissions, parity, tested) == []
    assert contract["bonito:gnome"][2] == "100"


def test_a_cell_with_no_promoted_digest_is_left_alone():
    contract, omissions, parity, tested = _sweeps(OLD)
    stage = _stage()
    stage["bonito"]["promoted"] = {}
    assert gms.bind_build_contract(stage, contract, omissions, parity, tested) == []


def test_build_stage_results_keeps_the_scoring_runs_desktop_contract():
    runs = [{"databaseId": "900", "conclusion": "success", "createdAt": "2026-12-06T12:00:00Z"}]
    jobs = [
        {"name": "🎣-bonito / generate_matrix", "conclusion": "success"},
        {"name": "🎣-bonito / gnome / Gate", "conclusion": "success"},
        _contract_job(),
        {"name": "🎣-bonito / gnome / Promote", "conclusion": "success",
         "steps": [{"name": f"promoted-digest: amd64={NEW}", "conclusion": "success"}]},
    ]

    def gh_json(*args):
        if args[0] == "api":
            return {"workflow_runs": [{"id": 900}]}
        if args[:2] == ("run", "list"):
            return runs
        if args[:2] == ("run", "view"):
            return {"jobs": jobs}
        raise AssertionError(args)

    with (
        mock.patch.object(gms, "_matrix", return_value={"bonito": {"gnome"}}),
        mock.patch.object(gms, "gh_json", gh_json),
    ):
        view = gms.build_stage_results()["bonito"]
    assert view["promoted"]["gnome"] == {"amd64": NEW}
    assert view["contract"]["gnome"]["run_id"] == "900"
    assert view["contract"]["gnome"]["parity"] == "success"
    # The Desktop contract job is not a Gate or Promote verdict.
    assert ("gnome", "Desktop contract") not in view["jobs"]


def test_the_axis_headlines_count_the_bound_build_verdicts():
    """#6162: the cells took the build's verdict while the headlines counted
    the sweep's, so matrix_snapshot.py refused the board and it went stale."""
    stage = _stage()
    sweep = {"bonito:gnome": ("fail", "2026-12-05", "100")}
    failed = {"bonito:gnome": ("failure", "2026-12-05", "100")}
    old = [{"variant": "bonito", "flavor": "gnome", "digest": OLD}]
    with mock.patch.multiple(
        gms,
        _collect_latest_results=lambda *a, **k: ({}, ""),
        latest_results=lambda *a, **k: {},
        overlay_tags=lambda: set(),
        image_installer_results_by_cell=lambda: {},
        contract_results=lambda: sweep,
        omissions_results=lambda: failed,
        parity_results=lambda: failed,
        _baseline_cells=lambda: (old, "2026-12-05", "100"),
        build_stage_results=lambda: stage,
    ):
        document, cells = gms.build_pair()
    for title, axis in (("Desktop Contract Sweep", "desktop"), ("Package parity", "parity")):
        section = document.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
        passed = int(re.search(r"\*\*(\d+) of \d+\*\* cells", section)[1])
        assert cells["bonito:gnome"][axis]["verdict"] == "pass"
        assert passed == sum(
            axes[axis]["verdict"] == "pass" for axes in cells.values() if axis in axes) == 1
