"""promote-stable.yml rebinds the overlays of each cell it wrote (RFC 018, #4154).

Promote no longer moves the bare tag of an existing cell, so the live-overlay
rebind that used to follow it has to follow `promote-stable.py apply`. apply
writes a results file; scripts/rebind-promoted-overlays.sh reads it and calls
the two dispatchers with the digest apply verified. gh is a stub, as in
test_live_overlay_follows_promote.py.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("promote_stable_rebind", ROOT / "scripts/promote-stable.py")
ps = importlib.util.module_from_spec(SPEC)
sys.modules["promote_stable_rebind"] = ps
SPEC.loader.exec_module(ps)

DIGEST = "sha256:" + "1" * 64
CONFIG = {
    "config": {"global_platforms": ["linux/amd64"]},
    "variants": [{
        "id": "skipjack", "platforms": ["linux/amd64"],
        "flavors": [
            {"id": "gnome", "build_image": True},
            {"id": "gnome-x13s", "build_image": True, "hardware": "x13s", "parent": "gnome"},
        ],
    }],
}


def row(status: str, written: bool, **extra) -> dict:
    return {"cell": "skipjack:gnome", "variant": "skipjack", "flavor": "gnome",
            "image": "skipjack", "tag": "gnome", "digest": DIGEST, "status": status,
            "written": written} | extra


def run_rebind(tmp_path: Path, rows: list[dict], gh_exit: int = 0, **env):
    config = tmp_path / "build-config.yml"
    config.write_text(yaml.safe_dump(CONFIG))
    results = tmp_path / "results.json"
    results.write_text(json.dumps({"action": "promote", "cells": rows}))
    calls = tmp_path / "gh-calls"
    gh = tmp_path / "bin/gh"
    gh.parent.mkdir()
    gh.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        printf '%s\\n' "$*" >> {calls}
        if [[ "$1" == api ]]; then echo active; exit 0; fi
        exit {gh_exit}
    """))
    gh.chmod(0o755)
    proc = subprocess.run(
        ["bash", str(ROOT / "scripts/rebind-promoted-overlays.sh"), str(results)],
        env=os.environ | {"EVENT_NAME": "schedule", "REPOSITORY": "tuna-os/tunaOS",
                          "REF": "refs/heads/main", "GH": str(gh), "RETRY_SLEEP": "0",
                          "TUNAOS_BUILD_CONFIG": str(config)} | env,
        text=True, capture_output=True)
    lines = calls.read_text().splitlines() if calls.exists() else []
    return proc, [line for line in lines if line.startswith("workflow run")]


def test_a_written_cell_dispatches_with_the_verified_digest(tmp_path):
    proc, runs = run_rebind(tmp_path, [row("PROMOTED", True)])
    assert proc.returncode == 0, proc.stderr
    assert ("workflow run live-overlay.yml --repo tuna-os/tunaOS --ref main "
            f"-f variant=skipjack -f flavors=gnome -f base_index_digest={DIGEST}") in runs
    assert ("workflow run build-skipjack.yml --repo tuna-os/tunaOS --ref main "
            "-f flavor=gnome-x13s") in runs


def test_a_rolled_back_cell_dispatches(tmp_path):
    proc, runs = run_rebind(tmp_path, [row("ROLLED BACK", True)])
    assert proc.returncode == 0, proc.stderr
    assert len(runs) == 2


@pytest.mark.parametrize("status", ["SKIPPED", "FAILED"])
def test_a_cell_apply_did_not_write_does_not_dispatch(tmp_path, status):
    proc, runs = run_rebind(tmp_path, [row(status, False)])
    assert proc.returncode == 0, proc.stderr
    assert runs == []


def test_a_dry_run_has_no_results_and_does_not_dispatch(tmp_path):
    """A dry run writes no plan, so apply never runs and no results file exists."""
    proc = subprocess.run(
        ["bash", str(ROOT / "scripts/rebind-promoted-overlays.sh"), str(tmp_path / "none.json")],
        env=os.environ | {"EVENT_NAME": "workflow_dispatch", "REPOSITORY": "tuna-os/tunaOS",
                          "REF": "refs/heads/main", "GH": "false"},
        text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr


def test_only_written_cells_dispatch_when_the_results_are_mixed(tmp_path):
    other = row("SKIPPED", False, cell="skipjack:kde", flavor="kde", tag="kde")
    proc, runs = run_rebind(tmp_path, [other, row("PROMOTED", True)])
    assert proc.returncode == 0, proc.stderr
    assert not any("flavors=kde" in r for r in runs)
    assert any("flavors=gnome" in r for r in runs)


def test_a_failed_dispatch_is_reported_by_exit_status(tmp_path):
    proc, _ = run_rebind(tmp_path, [row("PROMOTED", True)], gh_exit=1)
    assert proc.returncode == 1
    assert "could not dispatch" in proc.stderr


# ── apply writes the results file ────────────────────────────────────────────

def test_apply_results_carry_the_fields_the_rebind_reads():
    cell = ps.Cell("skipjack", "gnome", "ghcr.io/tuna-os/skipjack", "gnome",
                   ("linux/amd64",), (), 3)
    entry = {"cell": "skipjack:gnome", "variant": cell.variant, "flavor": cell.flavor,
             "image": "skipjack", "tag": cell.tag, "digest": DIGEST}
    plan = {"action": "promote"}
    out = ps.apply_results(plan, [(entry, "PROMOTED", "", []), (entry, "SKIPPED", "", []),
                                  (entry, "FAILED", "", [])])
    assert [c["written"] for c in out["cells"]] == [True, False, False]
    assert out["cells"][0] | {"written": 1} == {
        "cell": "skipjack:gnome", "variant": "skipjack", "flavor": "gnome", "image": "skipjack",
        "tag": "gnome", "digest": DIGEST, "status": "PROMOTED", "written": 1}
    rolled = ps.apply_results({"action": "rollback"}, [(entry, "ROLLED BACK", "", [])])
    assert rolled["cells"][0]["written"] is True


def test_plan_entries_name_the_cell_for_the_rebind():
    cell = ps.Cell("bonito-rawhide", "gnome", "ghcr.io/tuna-os/bonito", "gnome-rawhide",
                   ("linux/amd64",), (), 3)
    entry = ps.plan_entry(cell, "gnome-rawhide-20261026", DIGEST, None,
                          read=lambda ref: (DIGEST, {}))
    assert (entry["variant"], entry["flavor"], entry["image"], entry["tag"]) == (
        "bonito-rawhide", "gnome", "bonito", "gnome-rawhide")


# ── the workflow wiring ──────────────────────────────────────────────────────

WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/promote-stable.yml").read_text())


def test_only_the_rebind_job_has_actions_write():
    jobs = WORKFLOW["jobs"]
    assert jobs["rebind_overlays"]["permissions"]["actions"] == "write"
    assert "packages" not in jobs["rebind_overlays"]["permissions"]
    assert jobs["apply"]["permissions"]["packages"] == "write"
    assert "actions" not in jobs["apply"]["permissions"]
    assert WORKFLOW["permissions"]["actions"] == "read"


def test_a_dispatch_failure_does_not_fail_the_promotion():
    step = next(s for s in WORKFLOW["jobs"]["rebind_overlays"]["steps"]
                if "rebind-promoted-overlays.sh" in s.get("run", ""))
    assert step["continue-on-error"] is True
    assert WORKFLOW["jobs"]["rebind_overlays"]["needs"] == "apply"
