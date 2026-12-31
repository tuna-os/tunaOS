"""Image installer e2e: what each event runs (#5893, #5855).

A pull request runs one canary cell. A push to main and the Monday to Saturday
schedule run the promoted cells. The Sunday schedule runs the whole grid.

The workflow expressions are evaluated for each event, so the test checks
what a push, a pull request and a schedule run, not the text of the expression.
"""
import re
from pathlib import Path
from types import SimpleNamespace as NS

import yaml

WF = Path(__file__).resolve().parents[1] / ".github/workflows/image-installer.yml"


WEEKDAYS = "23 6 * * 1-6"
SUNDAY = "23 6 * * 0"


def _doc():
    d = yaml.safe_load(WF.read_text())
    d["on"] = d.get("on", d.get(True))
    return d


def _eval(
    expr,
    event,
    labels=(),
    cell="",
    publish=False,
    same_repo=True,
    branch="main",
    run_id=1,
    action="synchronize",
    label="",
    arm64=False,
    schedule="",
):
    """Evaluate the GitHub expression subset the workflow uses."""
    expr = expr.strip()
    m = re.fullmatch(r"\$\{\{(.*)\}\}", expr, re.S)
    py = (m.group(1) if m else expr).strip()
    py = re.sub(r"contains\(([\w.*]+),\s*('[^']*')\)", r"(\2 in \1)", py)
    py = py.replace("||", " or ").replace("&&", " and ").replace("!=", " != ")
    py = re.sub(r"(?<![=!<>])!(?!=)", " not ", py)
    py = py.replace("labels.*.name", "labels")
    py = re.sub(r"\b(github|inputs)\.", r"\1_", py)
    py = py.replace("event.", "event_").replace("pull_request.", "pr_")
    py = py.replace("event_repository.", "event_repository_").replace("label.", "label_")
    ns = {
        "format": lambda template, *args: template.format(*args),
        "github_event_name": event,
        "github_event_schedule": schedule,
        "github_repository": "o/r",
        "github_event_pr_head_repo_full_name": "o/r" if same_repo else "x/y",
        "github_event_pull_request_head_repo_full_name": "o/r" if same_repo else "x/y",
        "github_event_pull_request_labels": list(labels),
        "github_event_action": action,
        "github_event_label_name": label,
        "github_run_id": run_id,
        "github_ref": f"refs/heads/{branch}",
        "github_ref_name": branch,
        "github_event_repository_default_branch": "main",
        "inputs_cell": cell,
        "inputs_publish": publish,
        "inputs_arm64": arm64,
        "inputs_tunaos_ref": "",
        "inputs_live_kargs": "",
    }
    py = py.replace("github_event_pull_request_labels", "labels")
    ns["labels"] = list(labels)
    class _NS(dict):
        def __missing__(self, k):
            if k.startswith("inputs_"):
                return ""
            raise NameError(k)

    return eval(py, {}, _NS(ns))


def _filter(event, **kw):
    env = _doc()["jobs"]["resolve"]["steps"]
    step = next(s for s in env if s.get("id") == "matrix")
    return _eval(step["env"]["CELL_FILTER"], event, **kw)


def test_push_to_main_triggers_on_installer_paths():
    push = _doc()["on"]["push"]
    assert push["branches"] == ["main"]
    assert push["paths"] == ["installer-medium/**", ".github/workflows/image-installer.yml"]


def test_push_resolves_the_full_promoted_matrix():
    assert _filter("push") == ""  # empty filter: every promoted cell


def test_pull_request_resolves_one_canary_cell():
    cell = _filter("pull_request", labels=["run-installer-e2e"])
    assert re.fullmatch(r"[\w-]+:[\w-]+", cell)


def test_the_sunday_schedule_resolves_the_grid():
    assert _filter("schedule", schedule=SUNDAY) == "grid"


def test_the_weekday_schedule_resolves_the_promoted_cells():
    assert _filter("schedule", schedule=WEEKDAYS) == ""


def test_the_schedule_crons_are_the_ones_the_filter_reads():
    """Falsification: a cron edited in `on.schedule` but not in CELL_FILTER."""
    assert [entry["cron"] for entry in _doc()["on"]["schedule"]] == [WEEKDAYS, SUNDAY]
    steps = _doc()["jobs"]["resolve"]["steps"]
    expr = next(s for s in steps if s.get("id") == "matrix")["env"]["CELL_FILTER"]
    assert re.findall(r"event\.schedule == '([^']*)'", expr) == [SUNDAY]


def test_dispatch_cell_overrides_the_event_default():
    assert _filter("workflow_dispatch", cell="tromso:kde") == "tromso:kde"


def test_resolve_job_runs_on_push():
    cond = _doc()["jobs"]["resolve"]["if"]
    assert _eval(cond, "push") is True


def test_pull_request_cancels_superseded_runs_but_main_does_not():
    cip = _doc()["concurrency"]["cancel-in-progress"]
    assert _eval(cip, "pull_request") is True
    assert _eval(cip, "push") is False
    assert _eval(cip, "schedule") is False
    assert _eval(cip, "workflow_dispatch") is False
    assert _eval(cip, "workflow_dispatch", publish=True) is False


def test_push_never_publishes():
    pub = _doc()["jobs"]["e2e"]["env"]["PUBLISH"]
    assert not _eval(pub, "push")


def test_a_dispatch_publishes_only_from_the_default_branch():
    pub = _doc()["jobs"]["e2e"]["env"]["PUBLISH"]
    assert _eval(pub, "workflow_dispatch", publish=True)
    assert not _eval(pub, "workflow_dispatch", publish=True, branch="trial")
    assert not _eval(pub, "workflow_dispatch")


def _group(event, **kw):
    expr = _doc()["concurrency"]["group"]
    parts = re.split(r"(\$\{\{.*?\}\})", expr)
    return "".join(_eval(p, event, **kw) if p.startswith("${{") else p for p in parts)


def test_push_has_its_own_concurrency_group():
    push = _group("push")
    schedule = _group("schedule")
    dispatch_1 = _group("workflow_dispatch", run_id=1)
    dispatch_2 = _group("workflow_dispatch", run_id=2)
    assert push != schedule
    assert push != dispatch_1
    assert dispatch_1 != schedule
    assert dispatch_1 != dispatch_2
    assert _group("schedule", run_id=1) == _group("schedule", run_id=2)
    assert _group("pull_request", run_id=1) == _group("pull_request", run_id=2)
    assert _group("pull_request", action="labeled", label="run-installer-e2e", run_id=1) == _group("pull_request", run_id=2)
    assert _group("pull_request", action="labeled", label="other", run_id=1) != _group("pull_request", run_id=1)
    assert _group("pull_request", action="labeled", label="other", run_id=1) != _group("pull_request", action="labeled", label="other", run_id=2)


def test_publishing_dispatch_shares_concurrency_group_with_schedule():
    schedule = _group("schedule")
    publish_1 = _group("workflow_dispatch", publish=True, run_id=1)
    publish_2 = _group("workflow_dispatch", publish=True, run_id=2)
    non_publish = _group("workflow_dispatch", publish=False, run_id=1)
    assert publish_1 == schedule
    assert publish_1 == publish_2
    assert publish_1 != _group("push")
    assert publish_1 != non_publish
    assert _group("workflow_dispatch", publish=True, branch="trial", run_id=1) != publish_1


def test_arm64_dispatch_has_its_own_concurrency_group():
    arm64_1 = _group("workflow_dispatch", publish=True, arm64=True, run_id=1)
    arm64_2 = _group("workflow_dispatch", publish=True, arm64=True, run_id=2)
    assert arm64_1 != _group("schedule")
    assert arm64_1 != arm64_2


def test_arm64_dispatch_skips_resolve_job():
    cond = _doc()["jobs"]["resolve"]["if"]
    assert _eval(cond, "workflow_dispatch", arm64=True) is False
    assert _eval(cond, "workflow_dispatch", arm64=False) is True
    assert _eval(cond, "push") is True
    assert _eval(cond, "schedule") is True
