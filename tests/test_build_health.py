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
import subprocess
import sys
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


@pytest.fixture(scope="module")
def targets():
    spec = importlib.util.spec_from_file_location(
        "contract_targets", ROOT / "scripts" / "contracts" / "targets.py")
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


AMD64 = {"amd64": "sha256:" + "a" * 64}


def result(verdict, tested=None, **extra):
    """An axis record of matrix-provenance.json; `tested` None leaves out the digests."""
    digests = {} if tested is None else {"tested_digest": tested}
    return {"verdict": verdict, "date": "2026-12-23", "run": RUN + "8", **digests, **extra}


def cell(verdict="pass", date="2026-12-23", desktop="pass", **desktop_extra):
    return {
        "builds": {"verdict": verdict, "date": date, "run": RUN + "7" if date else ""},
        "desktop": {"verdict": desktop, "date": date, "run": RUN + "8",
                    "tested_digest": AMD64, **desktop_extra},
    }


def metadata(created="2026-12-23T01:00:00Z"):
    return {"id": 7, "run_attempt": 2, "head_sha": "b" * 40, "created_at": created,
            "path": ".github/workflows/build-bonito.yml",
            "run_started_at": "2026-12-23T02:00:00Z", "updated_at": "2026-12-23T03:00:00Z"}


def build(health, record, *, runs=None, platforms=("linux/amd64", "linux/arm64"), weekly=None):
    cells = {} if record is None else {"bonito:gnome": record}
    feed = health.build_feed(
        {"cells": cells}, COVERAGE, config(platforms),
        {RUN + "7": metadata()} if runs is None else runs, NOW, "c" * 40, weekly or {})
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


def test_a_boot_failure_covers_only_the_architecture_it_tested(health):
    _, rows = build(health, cell() | {"boots": result("fail", AMD64)})
    assert rows["linux/amd64"]["status"] == "failed"
    assert any("boot test failed" in reason for reason in rows["linux/amd64"]["reasons"])
    assert rows["linux/arm64"]["status"] == "unknown"


def test_a_boot_failure_of_another_digest_does_not_count(health):
    record = result("fail", AMD64, downgrade_reason="digest-mismatch")
    _, rows = build(health, cell() | {"boots": record})
    assert rows["linux/amd64"]["status"] == "unknown"


@pytest.mark.parametrize("axis", ["boots", "desktop"])
@pytest.mark.parametrize("record", [
    result("fail"),
    result("fail", {}),
    result("fail", {"riscv64": "sha256:" + "a" * 64}),
    result("fail", downgrade_reason="digest-unknown"),
])
def test_a_failure_that_names_no_known_architecture_is_failed(health, axis, record):
    """82 of the 162 `boots` records had no digest on 2026-12-23."""
    _, rows = build(health, cell() | {axis: record})
    for row in rows.values():
        assert row["status"] == "failed"
        assert any("does not name the architecture" in reason for reason in row["reasons"])


@pytest.mark.parametrize("axis", ["boots", "desktop"])
def test_a_pass_that_names_no_architecture_proves_none(health, axis):
    _, rows = build(health, cell(desktop="untested") | {axis: result("pass")})
    for row in rows.values():
        assert row["status"] == "unknown"
        assert row["contractStatus"] == "unknown"


@pytest.mark.parametrize("axis", ["builds", "boots", "desktop"])
def test_an_unknown_verdict_stops_the_refresh(health, axis):
    with pytest.raises(ValueError, match="cancelled"):
        build(health, cell() | {axis: result("cancelled", AMD64)})


def test_a_result_for_plain_amd64_does_not_cover_the_v2_build(health):
    """amd64 and amd64/v2 are two images of one tag, with two digests."""
    platforms = {"platform": "linux/amd64"}, {"platform": "linux/amd64/v2"}
    record = cell(desktop="fail")
    plain, v2 = (health.evaluate(target, record, True, {}, NOW, False) for target in platforms)
    assert (plain["contractStatus"], plain["status"]) == ("fail", "failed")
    assert (v2["contractStatus"], v2["status"]) == ("unknown", "unknown")
    record["desktop"]["tested_digest"] = {"amd64/v2": "sha256:" + "a" * 64}
    plain, v2 = (health.evaluate(target, record, True, {}, NOW, False) for target in platforms)
    assert (plain["contractStatus"], v2["contractStatus"]) == ("unknown", "fail")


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


@pytest.mark.parametrize(("date", "weekly", "status"), [
    ("2026-12-17", True, "unknown"),   # 6 days: the next weekly build is not due yet
    ("2026-12-14", True, "stale"),     # 9 days: a weekly build did not come
    ("2026-12-17", False, "stale"),    # a nightly image has no such window
    ("2026-12-23", True, "unknown"),
])
def test_a_weekly_image_is_stale_only_after_its_weekly_window(health, date, weekly, status):
    names = {"bonito": {"gnome"}} if weekly else {"bonito": {"gnome-hwe"}}
    runs = {RUN + "7": metadata(date + "T01:00:00Z")}
    _, rows = build(health, cell(date=date), runs=runs, weekly=names)
    row = rows["linux/amd64"]
    assert row["status"] == status
    assert any("once a week" in reason for reason in row["reasons"]) is weekly


def test_a_failed_weekly_build_is_failed(health):
    _, rows = build(health, cell("fail", "2026-12-17"), weekly={"bonito": {"gnome"}})
    assert rows["linux/amd64"]["status"] == "failed"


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


def test_the_target_list_is_the_current_matrix(targets):
    """A matrix change without a new list drops cells from the public page.

    To fix a failure: python3 scripts/contracts/targets.py --output
    schemas/build-health-required.json, then scripts/gen-build-health.py.
    """
    matrix = targets.load_matrix()
    assert COVERAGE == targets.coverage_document(matrix)
    listed = {}
    for row in COVERAGE["targets"]:
        target = row["target"]
        listed.setdefault(f"{target['variant']}:{target['flavor']}", set()).add(target["platform"])
    scheduled = targets.scheduled_platforms(matrix)
    assert listed.keys() == scheduled.keys()
    for name, platforms in scheduled.items():
        assert platforms <= listed[name], name


def test_the_resolver_prints_the_list_for_the_docs_check():
    """tuna-os/docs runs this exact command on its pinned checkout."""
    done = subprocess.run([sys.executable, "scripts/contracts/targets.py"], cwd=ROOT,
                          check=True, capture_output=True, text=True)
    assert json.loads(done.stdout) == COVERAGE


def resolved(targets, variant, flavor, **variant_extra):
    matrix = config()
    matrix["variants"] = [{"id": variant, "flavors": [{"build_image": True, **flavor}],
                           **variant_extra}]
    return targets.coverage_document(matrix)["targets"]


@pytest.mark.parametrize(("variant", "flavor", "scheduled", "expected"), [
    # A platform that supply problems remove from the schedule stays listed.
    ("guppy", "gnome", ["linux/amd64"], {"linux/amd64", "linux/arm64"}),
    ("yellowfin", "cosmic", ["linux/amd64"], {"linux/amd64", "linux/amd64/v2", "linux/arm64"}),
    # A scheduled platform outside the support policy is listed too.
    ("skipjack", "gnome", ["linux/amd64", "linux/amd64/v2"],
     {"linux/amd64", "linux/amd64/v2", "linux/arm64"}),
    # The hardware limits these flavors to one architecture.
    ("yellowfin", "gnome-nvidia", ["linux/amd64"], {"linux/amd64"}),
    ("bonito", "gnome-t2", ["linux/amd64"], {"linux/amd64"}),
    ("bonito", "gnome-asahi", ["linux/arm64"], {"linux/arm64"}),
    ("bonito", "gnome-x13s", ["linux/arm64"], {"linux/arm64"}),
])
def test_the_list_joins_the_support_policy_and_the_schedule(
        targets, variant, flavor, scheduled, expected):
    rows = resolved(targets, variant, {"id": flavor, "platforms": scheduled})
    assert {row["target"]["platform"] for row in rows} == expected


def test_a_flavor_that_builds_no_image_is_not_listed(targets):
    assert resolved(targets, "bonito", {"id": "gnome", "build_image": False}) == []


def test_the_list_names_the_published_image(targets):
    rows = resolved(targets, "bonito-rawhide", {"id": "gnome"},
                    publish_name="bonito", tag_suffix="rawhide")
    assert {tuple(row["publication"].values()) for row in rows} == {
        ("ghcr.io/tuna-os/bonito", "gnome-rawhide")}


@pytest.mark.parametrize(("variant", "amd64"), [
    # `-march` in the OPTFLAGS of the distribution's own x86_64 packages.
    # targets.py gives the packages that were read and the command.
    ("yellowfin", "x86-64-v3"), ("albacore", "x86-64-v3"),
    ("skipjack", "x86-64-v3"), ("wahoo", "x86-64-v3"), ("bonito", "x86-64"),
])
def test_the_cpu_baseline_is_the_one_the_packages_are_compiled_for(targets, variant, amd64):
    rows = resolved(targets, variant, {"id": "gnome", "platforms": [
        "linux/amd64", "linux/amd64/v2", "linux/arm64"]})
    assert {row["target"]["platform"]: row["target"]["cpuBaseline"] for row in rows} == {
        "linux/amd64": amd64, "linux/amd64/v2": "x86-64-v2", "linux/arm64": "armv8-a"}


def test_a_schedule_change_inside_the_policy_keeps_the_digest(targets):
    """The Worker answers 503 on a new digest, so only a new target may change it."""
    both = targets.coverage_document(config())
    assert targets.coverage_document(config(("linux/amd64",))) == both
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", both["coverageDigest"])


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
