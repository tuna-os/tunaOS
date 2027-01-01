"""scripts/renovate-health.py decides which repositories have a stuck Renovate."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("renovate_health", ROOT / "scripts/renovate-health.py")
health = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(health)

TODAY = date(2026, 12, 31)
PRESET = '{"extends": ["local>tuna-os/.github"]}'


def item(repo, title, number=1, created="2026-12-30", body=""):
    return {
        "repository_url": f"https://api.github.com/repos/tuna-os/{repo}",
        "title": title,
        "number": number,
        "created_at": f"{created}T00:00:00Z",
        "body": body,
    }


def one(open_prs=(), issues=(), config=("found", PRESET), fork=False, recent=()):
    data = {
        "repos": [{"name": "r", "archived": False, "fork": fork}],
        "open_prs": list(open_prs),
        "recent_prs": list(recent),
        "issues": list(issues),
        "configs": {"r": {"state": config[0], "text": config[1]}},
    }
    return health.classify(data, TODAY)[0]


def test_quiet_configured_repository_is_ok():
    assert one()["status"] == health.OK


@pytest.mark.parametrize(
    "kwargs",
    [
        {"issues": [item("r", "Action Required: Fix Renovate Configuration")]},
        {"open_prs": [item("r", "Configure Renovate")], "config": ("missing", "")},
        {"open_prs": [item("r", "chore: Configure Renovate")], "config": ("missing", "")},
    ],
)
def test_config_error_or_unmerged_onboarding_is_halted(kwargs):
    assert one(**kwargs)["status"] == health.HALTED


def test_pr_older_than_the_limit_is_stalled_and_a_newer_one_is_not():
    assert one(open_prs=[item("r", "update x", created="2026-12-16")])["status"] == health.STALLED
    assert one(open_prs=[item("r", "update x", created="2026-12-17")])["status"] == health.OK


def test_missing_config_counts_for_own_repositories_only():
    assert one(config=("missing", ""))["status"] == health.UNCONFIGURED
    assert one(config=("missing", ""), fork=True)["status"] == health.OK


def test_an_unreadable_config_is_not_reported_as_missing():
    assert one(config=("unknown", ""))["status"] == health.OK


def test_config_without_the_org_preset_is_a_warning():
    assert one(config=("found", '{"extends": ["config:base"]}'))["status"] == health.WARNING


def test_dashboard_faults_are_read_and_release_timestamp_noise_is_not():
    body = "\n".join(
        [
            "## Repository Problems",
            " - ⚠️ WARN: Some release(s) did not have a releaseTimestamp, but proceeding",
            " - ⚠️ WARN: Error updating branch: update failure",
            "## Open",
            "> Renovate failed to look up the following dependencies: `a: no-result`, `b`.",
            "## Detected Dependencies",
            "## Errored",
        ]
    )
    problems = health.dashboard_problems(body)
    assert len(problems) == 2
    assert not any("releaseTimestamp" in p for p in problems)
    assert one(issues=[item("r", "Dependency Dashboard", body=body)])["status"] == health.WARNING


def test_worst_status_wins():
    row = one(
        issues=[item("r", "Action Required: Fix Renovate Configuration")],
        open_prs=[item("r", "update x", created="2026-11-01")],
    )
    assert row["status"] == health.HALTED
    assert len(row["reasons"]) == 2


def test_report_never_links_another_repository():
    """A bare owner/repo#N or repo#N in the issue body would notify that PR."""
    data = {
        "repos": [{"name": "r", "archived": False, "fork": False}],
        "open_prs": [item("r", "Configure Renovate", number=7)],
        "recent_prs": [],
        "issues": [],
        "configs": {},
    }
    report = health.render(health.classify(data, TODAY), data, TODAY)
    assert "`r#7`" in report
    assert "tuna-os/r#" not in report


def test_incomplete_search_fails_instead_of_reporting_health(monkeypatch):
    monkeypatch.setattr(
        health, "gh", lambda *a, **k: {"incomplete_results": True, "total_count": 1, "items": []}
    )
    with pytest.raises(RuntimeError):
        health.search("issues", "q", pause=0)
