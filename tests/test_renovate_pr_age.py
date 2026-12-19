"""A Renovate PR held for more than 7 days is reported in one issue.

Held bumps (checksum-pinned downloads are `automerge: false`) need a person,
and #4494 stayed open 23 days before anyone ran the checksum fix. The daily
renovate-pr-age.yml workflow keeps one issue listing every such PR.

Falsification: drop the schedule, widen the token, change the threshold, or
create an issue without first looking for the open one, and a test fails.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOC = yaml.safe_load((ROOT / ".github/workflows/renovate-pr-age.yml").read_text(encoding="utf-8"))
JOB = DOC["jobs"]["report"]
STEP = JOB["steps"][0]


def test_it_runs_daily() -> None:
    (cron,) = [entry["cron"] for entry in DOC.get("on", DOC.get(True))["schedule"]]
    assert cron.split()[2:] == ["*", "*", "*"]


def test_the_token_reads_prs_and_writes_only_issues() -> None:
    assert DOC["permissions"] == {}
    assert JOB["permissions"] == {"issues": "write", "pull-requests": "read"}
    assert all("uses" not in step for step in JOB["steps"]), "no checkout, no third-party action"


def test_the_threshold_is_seven_days_of_renovate_prs() -> None:
    assert STEP["env"]["MAX_DAYS"] == "7"
    assert "--author app/renovate" in STEP["run"]


def test_one_issue_is_updated_in_place_and_closed_when_clear() -> None:
    script = STEP["run"]
    assert script.index("gh issue list") < script.index("gh issue create")
    assert "gh issue edit" in script
    assert "gh issue close" in script
