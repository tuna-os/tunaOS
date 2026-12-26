"""tunaOS#5646: the matrix regenerates after the day's sweeps, not before.

What shipped: matrix-status.yml ran only on its 06:00 cron, before the
Desktop Contract Sweep (08:00) and Package Parity (08:40). GitHub started all
three hours late but in cron order (2026-12-08: matrix-status 48119462994
created 17:32, sweep 48148030355 created 19:56, parity 48157818291 created
20:47), so each board scored the previous day's sweeps. Every cell that a
nightly promoted in between read digest-mismatch on desktop,
no_silent_omissions and parity (marlin:gnome on the 2026-12-08 board: sweep
47920923031 tested amd64 sha256:7ee70e..., the cell published sha256:e8b4d6...).

What the test holds: a completed run of either sweep on main starts the
publishing job. The names in `workflow_run.workflows` are the `name:` of the
two sweep workflows, because a misspelt name never fires and fails nothing.
A run from another repository does not publish.

Falsification: structural. Remove the workflow_run trigger (origin/main
5c9e93621) and test_a_finished_sweep_regenerates_the_board fails; rename
"Package Parity" in package-parity.yml and it fails on the name.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


def _load(name: str) -> dict:
    doc = yaml.safe_load((WORKFLOWS / name).read_text())
    # PyYAML reads the bare key `on` as True.
    if True in doc:
        doc["on"] = doc.pop(True)
    return doc


def test_a_finished_sweep_regenerates_the_board():
    status = _load("matrix-status.yml")
    trigger = status["on"].get("workflow_run")
    assert trigger, "matrix-status.yml has no workflow_run trigger"
    sweeps = {
        _load("desktop-contract-sweep.yml")["name"],
        _load("package-parity.yml")["name"],
    }
    assert sweeps <= set(trigger["workflows"])
    assert trigger["types"] == ["completed"]
    assert trigger["branches"] == ["main"]


def test_the_workflow_run_event_reaches_the_publish_job_only_from_this_repo():
    publish = _load("matrix-status.yml")["jobs"]["publish"]
    # The job guard stays the plain exclusion tests/test_fork_safe_workflows.py
    # recognises; the repository check is the first step.
    assert publish["if"] == "github.event_name != 'pull_request'"
    first = publish["steps"][0]
    assert first["if"] == "github.event_name == 'workflow_run'"
    assert (
        "github.event.workflow_run.head_repository.full_name"
        in first["env"]["SWEEP_REPO"]
    )
    assert "exit 1" in first["run"]


def test_the_cron_backstop_stays():
    crons = [e["cron"] for e in _load("matrix-status.yml")["on"]["schedule"]]
    assert crons, "the daily cron backstop refreshes the board on a day no sweep finishes"
