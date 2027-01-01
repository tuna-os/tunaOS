"""A Renovate PR held for more than 7 days is reported in one issue.

Held bumps (checksum-pinned downloads are `automerge: false`) need a person,
and #4494 stayed open 23 days before anyone ran the checksum fix. The daily
renovate-pr-age.yml workflow keeps one issue listing every such PR.

Falsification: drop the schedule, widen the token, change the threshold,
reverse the age comparison, or swap the create and update branches, and a test
fails.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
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


TITLE = "[deps] Renovate PRs open longer than 7 days"
OLD, NEW = 9, 5  # days either side of the threshold


def _run(tmp_path: Path, ages: dict[int, int], issues: list[dict]) -> list[str]:
    """Run the step with a stub `gh`; return the issue writes it made."""
    now = datetime.now(UTC)
    prs = [
        {
            "number": number,
            "title": f"bump a|b {number}",
            "createdAt": (now - timedelta(days=age)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "url": f"https://example.test/{number}",
            "isDraft": False,
        }
        for number, age in ages.items()
    ]
    (tmp_path / "prs.json").write_text(json.dumps(prs))
    (tmp_path / "issues.json").write_text(json.dumps(issues))
    log = tmp_path / "gh.log"
    log.touch()
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'case "$1 $2" in\n'
        f'  "pr list") cat {tmp_path}/prs.json ;;\n'
        f'  "issue list") cat {tmp_path}/issues.json ;;\n'
        f'  *) printf "%s" "$*" | tr "\\n" "~" >>{log}; echo >>{log} ;;\n'
        "esac\n"
    )
    gh.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "MAX_DAYS": STEP["env"]["MAX_DAYS"],
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    result = subprocess.run(
        ["bash", "-c", STEP["run"]], env=env, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return log.read_text().splitlines()


def test_only_prs_past_the_threshold_are_listed_oldest_first(tmp_path: Path) -> None:
    (call,) = _run(tmp_path, {11: OLD, 12: NEW, 13: OLD + 20}, [])
    assert call.startswith("issue create") and TITLE in call
    assert "| #12 |" not in call
    assert call.index("| #13 |") < call.index("| #11 |")
    assert "bump a/b 11" in call, "a pipe in a title must not break the table"


def test_an_open_issue_is_rewritten_not_duplicated(tmp_path: Path) -> None:
    (call,) = _run(tmp_path, {11: OLD}, [{"number": 7, "title": TITLE}])
    assert call.startswith("issue edit 7 ") and "| #11 |" in call


def test_a_similar_title_is_not_the_tracking_issue(tmp_path: Path) -> None:
    (call,) = _run(tmp_path, {11: OLD}, [{"number": 7, "title": TITLE + " (old)"}])
    assert call.startswith("issue create")


@pytest.mark.parametrize("ages", [{}, {12: NEW}])
def test_the_issue_closes_when_no_pr_is_old(tmp_path: Path, ages: dict[int, int]) -> None:
    (call,) = _run(tmp_path, ages, [{"number": 7, "title": TITLE}])
    assert call.startswith("issue close 7 ")


def test_nothing_is_written_when_there_is_nothing_to_report(tmp_path: Path) -> None:
    assert _run(tmp_path, {12: NEW}, []) == []
