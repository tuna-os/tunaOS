"""tunaOS#6068: a base image that upstream stopped building was not visible.

centos-bootc:stream10 stayed at the build of 2026-11-13. Its pin resolved, so
the nightly pin check was green for 39 days.

Falsification: behavioural. The tests run check-base-image-age.py against a
fake registry, and the workflow's issue step against a fake `gh`. Count an
unread image as recent, drop a variant or a date field, or swap the issue
branches, and a test fails.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("base_image_age", ROOT / "scripts/check-base-image-age.py")
age = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(age)
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/check-base-image-pins.yml").read_text())
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
CREATED = "org.opencontainers.image.created"


class FakeRegistry:
    """`images` maps a tag or digest to {arch: (config date, label, annotation)}."""

    def __init__(self, images, tags=None):
        self.images, self.tags = images, tags or {}

    def get(self, registry, path, repo):
        kind, _, reference = path.partition("/")
        reference = self.tags.get(reference, reference)
        if kind == "blobs":
            digest, arch = reference.split("/")
            date, label, _ = self.images[digest][arch]
            return {}, json.dumps({"created": date, "config": {"Labels": {CREATED: label} if label else None}})
        if "/" in reference:
            return {}, json.dumps({"config": {"digest": reference}})
        if reference not in self.images:
            raise OSError("HTTP Error 404")
        return {"Docker-Content-Digest": reference}, json.dumps({"manifests": [
            {"digest": f"{reference}/{arch}", "platform": {"os": "linux", "architecture": arch},
             "annotations": {CREATED: dates[2]} if dates[2] else {}}
            for arch, dates in self.images[reference].items()]})


def measure(images, tags=None, reference="q.example/a/b:t@sha256:pin", platforms=("linux/amd64",)):
    variants = {"v": {"base_image": reference, "platforms": list(platforms)}}
    return age.measure(variants, FakeRegistry(images, tags), NOW)


def day(text):
    return f"{text}T10:00:00.123456789Z"


@pytest.mark.parametrize("dates,days", [
    ((day("2026-12-01"), None, None), 20),
    # Tumbleweed: the label is right. Ubuntu: only the index entry has a date.
    ((day("2026-06-22"), day("2026-12-21"), None), 0),
    (("1970-01-01T00:00:00Z", None, day("2026-12-01")), 20),
], ids=["config", "label", "annotation"])
def test_the_build_date_is_found_in_each_place(dates, days):
    (row,) = measure({"sha256:pin": {"amd64": dates}}, {"t": "sha256:pin"})
    assert row["days"] == days


def test_the_oldest_platform_counts():
    images = {"sha256:pin": {"amd64": (day("2026-12-20"), None, None), "arm64": (day("2026-11-20"), None, None)}}
    (row,) = measure(images, {"t": "sha256:pin"}, platforms=["linux/amd64", "linux/amd64/v2", "linux/arm64"])
    assert row["date"] == "2026-11-20"


def test_the_report_says_if_the_tag_has_a_newer_image():
    images = {"sha256:pin": {"amd64": (day("2026-11-13"), None, None)},
              "sha256:new": {"amd64": (day("2026-12-19"), None, None)}}
    (behind,) = measure(images, {"t": "sha256:new"})
    assert "2026-12-19" in behind["note"]
    (stopped,) = measure(images, {"t": "sha256:pin"})
    assert stopped["note"] != behind["note"]
    _, old, _ = age.report([behind, stopped], 14)
    assert len(old) == 2


@pytest.mark.parametrize("images", [{}, {"sha256:pin": {"amd64": ("0001-01-01T00:00:00Z", None, None)}}])
def test_an_unread_image_is_unknown_and_not_recent(images):
    rows = measure(images)
    text, old, unknown = age.report(rows, 14)
    assert (len(old), len(unknown)) == (0, 1)
    assert "unknown" in text


def test_every_configured_variant_is_measured():
    variants = tomllib.loads((ROOT / "tunaos.toml").read_text())["variants"]
    rows = age.measure(variants, FakeRegistry({}), NOW)
    assert [row["variant"] for row in rows] == list(variants)


def test_a_check_that_reads_nothing_fails(monkeypatch, capsys):
    monkeypatch.setattr(age, "Registry", lambda: FakeRegistry({}))
    monkeypatch.setattr("sys.argv", ["check-base-image-age.py"])
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert age.main() == 1


@pytest.mark.parametrize("old,unknown,open_issue,action", [
    (2, 0, False, "issue create"),
    (2, 0, True, "issue edit 7"),
    (0, 0, True, "issue close 7"),
    (0, 1, True, None),
    (0, 0, False, None),
])
def test_one_issue_follows_the_result(tmp_path, old, unknown, open_issue, action):
    step = WORKFLOW["jobs"]["age"]["steps"][-1]
    title = "[deps] Base images older than 14 days"
    (tmp_path / "age.md").write_text("report\n")
    (tmp_path / "issues").write_text(json.dumps([{"number": 7, "title": title}] if open_issue else []))
    gh = tmp_path / "gh"
    gh.write_text(f'#!/bin/bash\n[[ "$2" == list ]] && exec cat {tmp_path}/issues\necho "$*" >>{tmp_path}/log\n')
    gh.chmod(0o755)
    subprocess.run(["bash", "-c", step["run"]], check=True, env={
        **os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path),
        "OLD": str(old), "UNKNOWN": str(unknown)})
    log = (tmp_path / "log").read_text() if (tmp_path / "log").exists() else ""
    assert log.startswith(action) if action else not log


def test_age_runs_nightly_beside_the_gate_and_only_its_job_writes_issues():
    assert WORKFLOW[True]["schedule"]
    assert "permissions" not in WORKFLOW["jobs"]["check"]
    assert WORKFLOW["jobs"]["age"]["permissions"] == {"contents": "read", "issues": "write"}
    # build-variant.yml runs this script before every build; age must not stop one.
    assert "check-base-image-age" not in (ROOT / ".github/workflows/build-variant.yml").read_text()
