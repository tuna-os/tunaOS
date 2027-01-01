"""A gate that GitHub has switched off must be reported (#5965).

bootc-lifecycle.yml asserts the `lifecycle` criterion. It was disabled for 68
days while tests/test_ci_contract.py passed, because the YAML had not changed.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "gate_liveness", ROOT / "scripts" / "check-gate-liveness.py")
gl = importlib.util.module_from_spec(_spec)
sys.modules["gate_liveness"] = gl
_spec.loader.exec_module(gl)

NOW = datetime(2026, 12, 22, 6, tzinfo=UTC)
OLD = NOW - timedelta(days=400)
WF = ".github/workflows/"

WORKFLOWS = {
    WF + "life.yml": {"name": "Life", "on": {"schedule": [{"cron": "0 5 * * 4"}]}},
    WF + "daily.yml": {"name": "Daily", "on": {"schedule": [{"cron": "0 5 * * *"}]}},
    WF + "reusable.yml": {"name": "Reusable", "on": {"workflow_call": None}},
    WF + "manual.yml": {"name": "Manual", "on": {"workflow_dispatch": None}},
}
CRITERIA = [
    {"id": "a", "freshness_sla_days": 8, "gates": [{"workflow": WF + "life.yml"}]},
    {"id": "b", "freshness_sla_days": 35,
     "gates": [{"workflow": WF + "life.yml"}, {"workflow": WF + "reusable.yml"}]},
]


def run(states=None, ages=None, exceptions=None):
    """Evaluate the fixture. states and ages (days) override a healthy default."""
    found = gl.subjects(WORKFLOWS, CRITERIA)
    live = {s.path: {"state": "active", "created": OLD} for s in found}
    for name, state in (states or {}).items():
        live[WF + name] = {"state": state, "created": OLD}
    runs = {WF + "life.yml": NOW - timedelta(days=5), WF + "daily.yml": NOW - timedelta(hours=20)}
    for name, age in (ages or {}).items():
        runs[WF + name] = None if age is None else NOW - timedelta(days=age)
    violations, notes = gl.evaluate(found, live, runs, exceptions or {}, NOW)
    return {name: why for name, (_, why) in violations.items()}, notes


def test_gated_and_scheduled_workflows_are_checked_against_their_limit():
    found = {s.name: s.limit_days for s in gl.subjects(WORKFLOWS, CRITERIA)}
    # The strictest criterion wins; no criterion means twice the cron gap; a
    # reusable gate has no schedule; a manual workflow is not checked.
    assert found == {"Life": 8, "Daily": 2, "Reusable": None}


def test_healthy_workflows_are_not_reported():
    assert run() == ({}, [])


@pytest.mark.parametrize("name, workflow", [("Life", "life.yml"), ("Reusable", "reusable.yml")])
@pytest.mark.parametrize("state", ["disabled_manually", "disabled_inactivity"])
def test_a_disabled_workflow_is_reported(name, workflow, state):
    violations, _ = run(states={workflow: state})
    assert list(violations) == [name]
    assert state in violations[name]


def test_an_overdue_workflow_is_reported():
    assert run(ages={"life.yml": 7.9})[0] == {}
    assert run(ages={"life.yml": 68})[0] == {
        "Life": "the last scheduled run was 2026-10-15, 68 days ago; the limit is 8 days"}
    assert list(run(ages={"daily.yml": 2.1})[0]) == ["Daily"]


def test_a_schedule_that_never_fired_is_reported_unless_the_workflow_is_new():
    assert "no scheduled run" in run(ages={"daily.yml": None})[0]["Daily"]
    daily = next(s for s in gl.subjects(WORKFLOWS, CRITERIA) if s.name == "Daily")
    assert gl.problem(daily, "active", NOW - timedelta(days=1), None, NOW) == ""


def test_a_workflow_that_github_does_not_list_is_reported():
    life = gl.subjects(WORKFLOWS, CRITERIA)
    violations, _ = gl.evaluate(life, {}, {}, {}, NOW)
    assert set(violations) == {"Life", "Daily", "Reusable"}


def test_an_exception_holds_until_its_date_and_then_expires():
    excuse = {WF + "life.yml": {"reason": "runner outage", "expires": date(2026, 12, 22)}}
    violations, notes = run(states={"life.yml": "disabled_manually"}, exceptions=excuse)
    assert violations == {}
    assert "Excused until 2026-12-22: runner outage" in notes[0]
    excuse[WF + "life.yml"]["expires"] = date(2026, 12, 21)
    violations, _ = run(states={"life.yml": "disabled_manually"}, exceptions=excuse)
    assert "exception expired on 2026-12-21" in violations["Life"]
    # Healthy again: say that the entry can go, and report nothing.
    violations, notes = run(exceptions=excuse)
    assert violations == {} and "remove its exception" in notes[0]


@pytest.mark.parametrize("entry", [
    "{workflow: x.yml, expires: 2027-01-01}",
    "{workflow: x.yml, reason: '', expires: 2027-01-01}",
    "{workflow: x.yml, reason: because}",
    "{workflow: x.yml, reason: because, expires: soon}",
])
def test_an_exception_without_a_reason_or_a_date_is_an_error(tmp_path, entry):
    path = tmp_path / "exceptions.yml"
    path.write_text(f"exceptions:\n  - {entry}\n")
    with pytest.raises(ValueError):
        gl.load_exceptions(path)


def test_the_committed_exceptions_name_checked_workflows():
    checked = {s.path for s in gl.subjects(
        gl.contract.load_workflows(), gl.contract.load_criteria())}
    assert set(gl.load_exceptions()) <= checked


def test_every_real_gate_and_schedule_has_a_limit():
    found = {s.path: s for s in gl.subjects(
        gl.contract.load_workflows(), gl.contract.load_criteria())}
    assert found[WF + "bootc-lifecycle.yml"].limit_days == 8
    assert found[WF + "reusable-build-image.yml"].limit_days is None
    assert all(s.limit_days for s in found.values() if s.scheduled)


def test_issues_open_once_and_close_on_recovery(monkeypatch):
    title = "[ci] {} is disabled or overdue".format
    issues = [{"number": 1, "title": title("Life")}, {"number": 2, "title": title("Gone")},
              {"number": 3, "title": "[ci] Gone scheduled run failed"}]
    calls = []

    def gh(args):
        calls.append(args)
        return json.dumps(issues) if args[:2] == ["issue", "list"] else ""
    monkeypatch.setattr(gl, "gh", gh)
    by_name = {s.name: s for s in gl.subjects(WORKFLOWS, CRITERIA)}
    gl.sync_issues({n: (by_name[n], "off") for n in ("Life", "Daily")}, "o/r", "url")
    writes = [c for c in calls if c[:2] != ["issue", "list"]]
    assert [c[:3] for c in writes] == [["issue", "close", "2"], ["issue", "create", "--repo"]]
    assert title("Daily") in writes[1]


def test_an_api_error_is_not_a_finding(monkeypatch):
    sleeps = []
    monkeypatch.setattr(gl.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(
        cmd, 1, "", "HTTP 502"))
    with pytest.raises(RuntimeError, match="502"):
        gl.gh(["api", "x"], sleep=sleeps.append)
    assert len(sleeps) == 3
    sleeps.clear()
    with pytest.raises(RuntimeError):
        gl.gh(["issue", "create"], sleep=sleeps.append)
    assert sleeps == [], "a write must not be repeated"


def test_the_check_runs_daily_and_files_issues():
    doc = yaml.safe_load((ROOT / ".github/workflows/matrix-status.yml").read_text())
    crons = [e["cron"] for e in gl.contract.triggers(doc)["schedule"]]
    assert min(map(gl.contract.cron_max_gap_days, crons)) == 1
    job = doc["jobs"]["gate-liveness"]
    assert job["if"] == (
        "github.event_name != 'pull_request' && github.event_name != 'workflow_run'")
    assert job["permissions"]["issues"] == "write"
    step = job["steps"][-1]
    assert "check-gate-liveness.py" in step["run"] and "--sync-issues" in step["env"]["SYNC"]


# ── A schedule added to an old workflow (#6603) ────────────────────────────
# attest-sbom.yml got a daily 04:40 schedule after that time of day, and was
# reported the same day because the workflow itself was old.

def fake_github(history, state="active"):
    """gh() for one old workflow with no scheduled run.

    history is newest first: (sha, days since commit, days since merge or
    None for a direct push, has a schedule).
    """
    ago = lambda days: (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    by_sha = {row[0]: row for row in history}

    def gh(args):
        url = next(a for a in args if a.startswith("repos/"))
        if "/actions/workflows?" in url:
            return json.dumps({"path": WF + "daily.yml", "state": state, "created_at": ago(400)})
        if "/runs?" in url:
            return ""
        if "/commits?path=" in url:
            return "".join(json.dumps({"sha": s, "date": ago(d)}) + "\n" for s, d, _, _ in history)
        if url.endswith("/pulls"):
            merged = by_sha[url.split("/")[-2]][2]
            return "" if merged is None else ago(merged) + "\n"
        if "/contents/" in url:
            on = "schedule: [{cron: '40 4 * * *'}]" if by_sha[url.split("ref=")[1]][3] \
                else "workflow_dispatch:"
            return f"on:\n  {on}\n"
        raise AssertionError(args)
    return gh


def check(monkeypatch, capsys, history, state="active"):
    monkeypatch.setattr(gl, "gh", fake_github(history, state))
    monkeypatch.setattr(gl, "datetime", type("Frozen", (datetime,), {
        "now": classmethod(lambda cls, tz=None: NOW)}))
    monkeypatch.setattr(gl.contract, "load_workflows",
                        lambda: {WF + "daily.yml": WORKFLOWS[WF + "daily.yml"]})
    monkeypatch.setattr(gl.contract, "load_criteria", lambda: [])
    monkeypatch.setattr(gl, "load_exceptions", lambda: {})
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert gl.main(["--repo", "o/r"]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("history", [
    # The schedule arrived today; the workflow is 400 days old.
    [("add", 0.1, 0.05, True), ("old", 9, 9, False)],
    # Committed long ago, merged today.
    [("add", 30, 0.05, True), ("old", 40, 40, False)],
    # A later edit keeps the schedule that arrived a day ago.
    [("edit", 0.1, 0.1, True), ("add", 1, 1, True), ("old", 9, 9, False)],
    # The file is new on the default branch.
    [("add", 1, None, True)],
])
def test_a_recently_added_schedule_is_not_overdue(monkeypatch, capsys, history):
    assert "0 not running" in check(monkeypatch, capsys, history)


@pytest.mark.parametrize("history", [
    [("add", 3, 3, True), ("old", 9, 9, False)],
    # A recent edit does not restart the clock.
    [("edit", 0.1, 0.1, True), ("add", 30, 30, True)],
    [("add", 30, None, True), ("old", 40, 40, False)],
])
def test_an_old_schedule_that_never_fired_is_still_reported(monkeypatch, capsys, history):
    out = check(monkeypatch, capsys, history)
    assert "1 not running" in out and "no scheduled run" in out


def test_a_disabled_workflow_with_a_new_schedule_is_still_reported(monkeypatch, capsys):
    out = check(monkeypatch, capsys, [("add", 0.1, 0.1, True)], state="disabled_manually")
    assert "disabled_manually" in out
