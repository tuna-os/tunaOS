"""docs/build-health.json is a feed that tunaos.org accepts (tunaOS#5986).

The Worker behind https://tunaos.org/api/build-health answers 503 unless the
feed matches the schema, names exactly the required targets, and never says
"healthy" without package evidence. These tests assert the same limits here,
where a failure stops the refresh pull request instead of the public page.
"""

import datetime as dt
import importlib.util
import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
NOW = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.UTC)
RUN = "https://github.com/tuna-os/tunaOS/actions/runs/"
COVERAGE = json.loads((SCHEMAS / "build-health-required.json").read_text())


@pytest.fixture(scope="module")
def health():
    spec = importlib.util.spec_from_file_location(
        "gen_build_health", ROOT / "scripts" / "gen-build-health.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_feed(feed):
    """What src/data/build-health.mjs in tuna-os/docs refuses."""
    schema = json.loads((SCHEMAS / "build-health.schema.json").read_text())
    identity = json.loads((SCHEMAS / "identity.schema.json").read_text())
    registry = Registry().with_resource(identity["$id"], Resource.from_contents(identity))
    jsonschema.Draft202012Validator(schema, registry=registry).validate(feed)
    assert feed["coverageDigest"] == COVERAGE["coverageDigest"]
    assert feed["freshnessPolicy"]["buildSeconds"] == 172800
    assert feed["freshnessPolicy"]["feedSeconds"] <= 86400
    key = lambda target: tuple(sorted(target.items()))
    published = [key(row["target"]) for row in feed["targets"]]
    assert len(published) == len(set(published))
    assert set(published) == {key(row["target"]) for row in COVERAGE["targets"]}
    for row in feed["targets"]:
        assert row["required"] is True
        # No package receipt is collected, so no row may claim health.
        assert row["status"] != "healthy"
        for evidence in (row["latestAttempt"] or {}).get("evidence", []):
            assert re.fullmatch(re.escape(RUN) + r"[1-9]\d*", evidence["url"])


def config(platforms=("linux/amd64", "linux/arm64")):
    return {"config": {"global_platforms": list(platforms)},
            "variants": [{"id": "bonito", "flavors": [{"id": "gnome", "build_image": True}]}]}


def cell(verdict="pass", date="2026-12-23", desktop="pass", **desktop_extra):
    return {
        "builds": {"verdict": verdict, "date": date, "run": RUN + "7" if date else ""},
        "desktop": {"verdict": desktop, "date": date, "run": RUN + "8",
                    "tested_digest": {"amd64": "sha256:" + "a" * 64}, **desktop_extra},
    }


def metadata(created="2026-12-23T01:00:00Z"):
    return {"id": 7, "run_attempt": 2, "head_sha": "b" * 40, "created_at": created,
            "path": ".github/workflows/build-bonito.yml",
            "run_started_at": "2026-12-23T02:00:00Z", "updated_at": "2026-12-23T03:00:00Z"}


def build(health, record, *, runs=None, platforms=("linux/amd64", "linux/arm64")):
    cells = {} if record is None else {"bonito:gnome": record}
    feed = health.build_feed(
        {"cells": cells}, COVERAGE, config(platforms),
        {RUN + "7": metadata()} if runs is None else runs, NOW, "c" * 40)
    check_feed(feed)
    return feed, {row["target"]["platform"]: row for row in feed["targets"]
                  if (row["target"]["variant"], row["target"]["flavor"]) == ("bonito", "gnome")}


def test_a_promoted_cell_names_its_run_and_stays_unproven(health):
    feed, rows = build(health, cell())
    row = rows["linux/amd64"]
    assert row["status"] == "unknown" and row["reasons"]
    assert row["contractStatus"] == "pass"
    assert row["latestAttempt"]["status"] == "success"
    assert row["latestAttempt"]["identity"]["runId"] == 7
    assert row["latestAttempt"]["identity"]["runAttempt"] == 2
    assert feed["collection"]["status"] == "degraded"


def test_a_contract_result_covers_only_the_architecture_it_tested(health):
    _, rows = build(health, cell(desktop="fail"))
    assert rows["linux/amd64"]["status"] == "failed"
    assert rows["linux/arm64"]["contractStatus"] == "unknown"
    assert rows["linux/arm64"]["status"] == "unknown"


def test_a_result_for_another_digest_does_not_count(health):
    _, rows = build(health, cell(desktop="fail", downgrade_reason="digest-mismatch"))
    assert rows["linux/amd64"]["contractStatus"] == "stale"
    assert rows["linux/amd64"]["status"] != "failed"


def test_a_failed_build_is_failed(health):
    _, rows = build(health, cell("fail"))
    assert rows["linux/arm64"]["status"] == "failed"
    assert rows["linux/arm64"]["latestAttempt"]["status"] == "failed"


def test_an_old_pass_is_stale_even_after_a_rerun(health):
    old = {RUN + "7": metadata("2026-12-19T01:00:00Z")}
    _, rows = build(health, cell(date="2026-12-19"), runs=old)
    assert rows["linux/amd64"]["status"] == "stale"
    _, rows = build(health, cell(date="2026-12-19"), runs={})
    assert rows["linux/amd64"]["status"] == "stale"


@pytest.mark.parametrize("record", [None, cell("untested", "", "untested")])
def test_a_cell_without_a_build_verdict_is_missing(health, record):
    _, rows = build(health, record)
    assert rows["linux/amd64"]["status"] == "missing"
    assert rows["linux/amd64"]["latestAttempt"] is None


def test_an_unscheduled_platform_does_not_take_the_cell_verdict(health):
    _, rows = build(health, cell(), platforms=("linux/amd64",))
    assert rows["linux/amd64"]["scheduled"] is True
    assert rows["linux/arm64"]["scheduled"] is False
    assert rows["linux/arm64"]["status"] == "missing"
    assert rows["linux/arm64"]["latestAttempt"] is None


def test_unreadable_run_metadata_is_reported_and_invents_nothing(health):
    feed, rows = build(health, cell(), runs={})
    assert rows["linux/amd64"]["latestAttempt"] is None
    sources = {source["id"]: source["status"] for source in feed["collection"]["sources"]}
    assert sources["github-actions-runs"] == "unavailable"


def test_the_committed_feed_is_valid():
    check_feed(json.loads((ROOT / "docs" / "build-health.json").read_text()))


def test_the_scheduled_refresh_generates_and_commits_the_feed():
    workflow = yaml.safe_load((ROOT / ".github/workflows/matrix-status.yml").read_text())
    # PyYAML reads the bare key `on` as True.
    assert workflow[True]["schedule"]
    runs = [str(step.get("run", "")) for step in workflow["jobs"]["publish"]["steps"]]
    generate = next(i for i, run in enumerate(runs) if "gen-build-health.py" in run)
    assert runs[generate].index("gen-matrix-status.py") < runs[generate].index("gen-build-health.py")
    push = next(i for i, run in enumerate(runs) if "git push" in run)
    assert generate < push
    for command in ("git add", "git diff --quiet"):
        assert any(command in line and "docs/build-health.json" in line
                   for line in runs[push].splitlines()), command


def test_each_build_run_is_read_once(health, monkeypatch):
    calls = []
    monkeypatch.setattr(health, "gh_json", lambda args: calls.append(args) or metadata())
    cells = {"a:base": cell(), "a:gnome": cell(), "a:kde": cell("untested", "", "untested")}
    assert health.fetch_runs(cells) == {RUN + "7": metadata()}
    assert calls == [["api", "repos/tuna-os/tunaOS/actions/runs/7"]]
