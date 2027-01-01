"""tunaOS#5608: a branch head could not run the Snapper boot gate before merge.

The `gate` job of build-snapper.yml was skipped on an ordinary pull request,
and a workflow_dispatch on a branch ran only `resolve` (run 53129168227
reported success with every gate skipped). The merge queue's Snapper build is
advisory, so a strict session snap could reach main without a boot. This holds
that a non-main dispatch runs the gate and never publishes.

Falsification: behavioural. The test evaluates the real `if` expressions of
both jobs. Without the dispatch clause in the gate condition, the branch
dispatch cases fail.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / ".github/workflows/build-snapper.yml").read_text())["jobs"]
REPO = "tuna-os/tunaos"


def runs(job: str, event: str, ref: str, head_ref: str = "", head_repo: str = "") -> bool:
    """Evaluate the job's `if`: only ==, !=, &&, || and string contexts."""
    context = {
        "github.event_name": event,
        "github.ref": ref,
        "github.head_ref": head_ref,
        "github.repository": REPO,
        "github.event.pull_request.head.repo.full_name": head_repo,
    }
    expression = JOBS[job]["if"].replace("&&", " and ").replace("||", " or ")
    expression = re.sub(r"github\.[a-z_.]+", lambda m: repr(context[m.group()]), expression)
    return eval(expression, {"__builtins__": {}})


@pytest.mark.parametrize("ref", ["refs/heads/hive-lite/5608", "refs/tags/v1"])
def test_a_dispatch_off_main_runs_the_gate_and_does_not_publish(ref):
    assert runs("gate", "workflow_dispatch", ref)
    assert not runs("publish", "workflow_dispatch", ref)


@pytest.mark.parametrize("event", ["workflow_dispatch", "push"])
def test_main_publishes_and_leaves_the_gate_to_publish(event):
    assert runs("publish", event, "refs/heads/main")
    assert not runs("gate", event, "refs/heads/main")


def test_an_ordinary_pull_request_still_skips_both_jobs():
    for job in ("gate", "publish"):
        assert not runs(job, "pull_request", "refs/pull/1/merge", "topic", REPO), job
