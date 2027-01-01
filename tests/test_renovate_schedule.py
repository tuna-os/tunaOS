"""Renovate churn is scheduled; security updates are not (CI cost, 2026-11).

Docker digest bumps were most of the week's Renovate merges, each one a full PR
pipeline run, a merge-queue run and a push run. The schedule coalesces them.
Falsification: removing a schedule, or scheduling vulnerability alerts, fails.
"""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS = json.loads((Path(__file__).parents[1] / "renovate.json").read_text(encoding="utf-8"))
RULES = SETTINGS["packageRules"]


def _rule(**match):
    found = [r for r in RULES if all(r.get(k) == v for k, v in match.items())]
    assert len(found) == 1, match
    return found[0]


def test_docker_digest_bumps_run_once_a_day() -> None:
    # matchPackageNames=None: the general rule, not a variant base image rule.
    rule = _rule(matchDatasources=["docker"], matchUpdateTypes=["digest"], matchPackageNames=None)
    assert rule["schedule"] == ["before 6am"]
    assert "automerge" not in rule, "the automerge decision lives in the blanket rule"


def test_workflow_and_npm_tooling_bumps_run_weekly() -> None:
    actions = next(r for r in RULES if "custom.regex" in r.get("matchManagers", []))
    assert actions["schedule"] == ["before 6am on monday"]
    assert actions["matchFileNames"] == [".github/workflows/**"]
    npm = _rule(matchDatasources=["npm"])
    assert npm["schedule"] == ["before 6am on monday"]
    assert npm["groupName"] == "npm tooling"


def test_the_docker_rule_comes_after_the_workflow_rule() -> None:
    """A docker image in a workflow file matches both; the later rule wins."""
    order = [i for i, r in enumerate(RULES) if "schedule" in r]
    names = [
        RULES[i].get("matchDatasources") or RULES[i].get("matchManagers") or RULES[i].get("matchDepNames")
        for i in order
    ]
    assert names[:3] == [["github-actions", "custom.regex"], ["npm"], ["docker"]]


def test_the_ubuntu_core_desktop_pin_is_checked_daily_after_the_weekly_workflow_rule() -> None:
    """The pin lives in workflow files; its daily schedule must be the later rule."""
    workflow_rule = next(i for i, r in enumerate(RULES) if "custom.regex" in r.get("matchManagers", []))
    ucd = [i for i, r in enumerate(RULES) if r.get("matchDepNames") == ["canonical/ubuntu-core-desktop"]]
    assert len(ucd) == 1
    assert ucd[0] > workflow_rule
    assert RULES[ucd[0]]["schedule"] == ["before 6am"]


def test_pull_request_pressure_is_bounded() -> None:
    # Concurrency is capped by the org throttle preset (prConcurrentLimit 3);
    # a local override would shadow it, so its absence is the contract.
    assert "prConcurrentLimit" not in SETTINGS
    assert 1 <= SETTINGS["prHourlyLimit"] <= 4


def test_security_updates_are_never_scheduled() -> None:
    alerts = SETTINGS["vulnerabilityAlerts"]
    assert alerts["schedule"] == ["at any time"]
