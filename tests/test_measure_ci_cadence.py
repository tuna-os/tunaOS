"""scripts/measure-ci-cadence.py measures the #5856 cadence change, or refuses.

A wrong number here would settle an issue on bad evidence, so the cases cover
both the arithmetic and every way a partial reading could look complete. The
GitHub API is stubbed at subprocess.run; nothing here uses the network.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "measure-ci-cadence.py"

spec = importlib.util.spec_from_file_location("measure_ci_cadence", SCRIPT)
measure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(measure)

NOW = datetime(2027, 1, 2, tzinfo=UTC)
BEFORE, AFTER = "2026-12-17", "2026-12-25"


def run(run_id, day=BEFORE, conclusion="success", status="completed", event="schedule"):
    return {
        "id": run_id,
        "event": event,
        "status": status,
        "conclusion": conclusion,
        "created_at": f"{day}T01:00:00Z",
    }


def job(job_id, start, end, *, conclusion="success", attempt=1, name=None, runner=True, day=BEFORE):
    return {
        "id": job_id,
        "name": name or f"job{job_id}",
        "status": "completed",
        "conclusion": conclusion,
        "run_attempt": attempt,
        "runner_id": job_id if runner else 0,
        "runner_name": f"runner{job_id}" if runner else "",
        "started_at": f"{day}T{start}:00Z",
        "completed_at": f"{day}T{end}:00Z",
    }


class Api:
    """A stand-in for `gh api` that serves pages of the fixture."""

    def __init__(self, runs=None, jobs=None):
        self.runs = runs or {}
        self.jobs = jobs or {}
        self.missing = {}  # path fragment -> items GitHub counts but does not return
        self.fail = None  # path fragment whose request fails
        self.error = "gh: Server Error (HTTP 502)"  # what gh writes when it fails
        self.failures = None  # how many matching requests fail; None means all
        self.event = "schedule"  # the event every run listing must ask for
        self.paths = []

    def __call__(self, argv, **_kwargs):
        assert argv[:2] == ["gh", "api"] and len(argv) == 3, argv
        path = argv[2]
        self.paths.append(path)
        if self.fail and self.fail in path and self.failures != 0:
            if self.failures:
                self.failures -= 1
            return subprocess.CompletedProcess(argv, 1, "", self.error)
        url = urlparse(path)
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        parts = url.path.split("/")
        if parts[4] == "workflows":
            assert query["event"] == self.event
            first, last = query["created"].split("..")
            key = "workflow_runs"
            items = [r for r in self.runs.get(parts[5], []) if first <= r["created_at"] <= last]
        else:
            assert query["filter"] == "all"
            key, items = "jobs", self.jobs.get(int(parts[5]), [])
        total = len(items) + sum(n for part, n in self.missing.items() if part in path)
        page, size = int(query["page"]), int(query["per_page"])
        body = {"total_count": total, key: items[(page - 1) * size : page * size]}
        return subprocess.CompletedProcess(argv, 0, json.dumps(body), "")


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """The waits between retries, recorded instead of slept."""
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)
    return waits


@pytest.fixture
def cli(monkeypatch, tmp_path, capsys):
    output, summary = tmp_path / "cadence.json", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def invoke(api, *args, workflows="a.yml", now=NOW):
        monkeypatch.setattr(subprocess, "run", api)
        try:
            code = measure.main(["--workflows", workflows, "--output", str(output), *args], now=now)
        except SystemExit as exc:
            code = exc.code
        captured = capsys.readouterr()
        if code:
            # A refusal must leave nothing that could be read as a result.
            assert captured.out == ""
            assert not output.exists() and not summary.exists()
            return code, captured.err
        assert summary.read_text() == captured.out
        return json.loads(output.read_text()), captured.out

    return invoke


def test_job_minutes_count_every_attempt_and_no_idle_job(cli):
    jobs = [
        job(1, "01:00", "01:30", conclusion="failure", name="build"),
        job(2, "01:00", "01:10", name="plan"),
        job(3, "01:00", "01:40", conclusion="skipped", runner=False),
        # Cancelled in the queue: the timestamps span the wait, not work.
        job(4, "01:00", "01:50", conclusion="cancelled", runner=False),
        job(5, "02:00", "02:30", name="build", attempt=2),
        # Attempt 2 repeating a job that attempt 1 already ran.
        {**job(2, "01:00", "01:10", name="plan", attempt=2), "id": 6},
    ]
    result, _ = cli(Api({"a.yml": [run(10)]}, {10: jobs}))
    stats = result["workflows"]["a.yml"]["before"]
    assert stats["job_minutes"] == 70
    assert stats["job_minutes_per_day"] == 10
    assert stats["jobs_per_run"] == 4  # both builds, plan, and the job cancelled in the queue
    assert stats["wall_minutes_median"] == stats["wall_minutes_max"] == 90
    assert result["total"]["before"] == stats


def test_peak_counts_overlapping_jobs_but_not_touching_ones(cli):
    runs = {"a.yml": [run(10)], "b.yml": [run(20)]}
    jobs = {
        10: [job(1, "01:00", "02:00"), job(2, "02:00", "03:00"), job(3, "03:00", "03:00")],
        20: [job(4, "01:30", "01:45"), job(5, "02:15", "02:30"), job(6, "02:20", "04:00")],
    }
    result, _ = cli(Api(runs, jobs), workflows="a.yml,b.yml")
    assert result["workflows"]["a.yml"]["before"]["peak_concurrent_jobs"] == 1
    assert result["workflows"]["b.yml"]["before"]["peak_concurrent_jobs"] == 2
    assert result["total"]["before"]["peak_concurrent_jobs"] == 3


def test_failure_rate_keeps_cancelled_runs_apart(cli):
    conclusions = ["failure", "timed_out", "startup_failure", "cancelled", "success"]
    runs = [run(10 + n, conclusion=c) for n, c in enumerate(conclusions)]
    result, table = cli(Api({"a.yml": runs}))
    stats = result["workflows"]["a.yml"]["before"]
    assert (stats["failed_runs"], stats["completed_runs"], stats["cancelled_runs"]) == (3, 5, 1)
    assert stats["failure_rate"] == 0.6
    assert "3/5 (60.0%)" in table


def test_a_workflow_without_runs_reports_zero_and_na(cli):
    api = Api({"a.yml": [run(10), run(11, day="2026-12-23"), run(12, event="push")]})
    result, table = cli(api, workflows="a.yml,daily-verify.yml")
    stats = result["workflows"]["daily-verify.yml"]["after"]
    assert stats["runs"] == stats["job_minutes_per_day"] == stats["peak_concurrent_jobs"] == 0
    for ratio in ("jobs_per_run", "failure_rate", "wall_minutes_median", "wall_minutes_max"):
        assert stats[ratio] is None
    assert "n/a" in table
    # Only the scheduled run inside the window counts.
    assert result["workflows"]["a.yml"]["before"]["runs"] == 1


def test_every_page_of_jobs_is_read(cli):
    api = Api({"a.yml": [run(10)]}, {10: [job(n, "01:00", "01:07") for n in range(1, 251)]})
    result, _ = cli(api)
    stats = result["workflows"]["a.yml"]["before"]
    assert stats["jobs_per_run"] == stats["peak_concurrent_jobs"] == 250
    assert stats["job_minutes_per_day"] == 250


@pytest.mark.parametrize("listing", ["workflows/a.yml/runs", "runs/10/jobs"])
def test_a_truncated_or_failed_listing_is_an_error(cli, listing):
    api = Api({"a.yml": [run(10)]}, {10: [job(1, "01:00", "01:10")]})
    api.missing = {listing: 1}
    code, _ = cli(api)
    assert code == 1
    api.missing, api.fail = {}, listing
    code, err = cli(api)
    assert code == 1 and "HTTP 502" in err


@pytest.mark.parametrize(
    "error",
    [
        "gh: HTTP 500",
        "gh: Server Error (HTTP 502)",
        "gh: Service Unavailable (HTTP 503)",
        "gh: Gateway Timeout (HTTP 504)",
        'Get "https://api.github.com/x": net/http: TLS handshake timeout',
        'Get "https://api.github.com/x": dial tcp 192.0.2.1:443: i/o timeout',
        'Get "https://api.github.com/x": read tcp 192.0.2.2:1->192.0.2.1:443: read: connection reset by peer',
        'Get "https://api.github.com/x": stream error: stream ID 1; CANCEL; received from peer',
        'Get "https://api.github.com/x": http2: client connection lost',
        'Get "https://api.github.com/x": http2: server sent GOAWAY and closed the connection',
        'Get "https://api.github.com/x": unexpected EOF',
    ],
)
def test_a_transient_error_is_retried_into_the_same_result(cli, sleeps, tmp_path, error):
    api = Api({"a.yml": [run(10)]}, {10: [job(1, "01:00", "01:10")]})
    clean, _ = cli(api)
    (tmp_path / "cadence.json").unlink()
    (tmp_path / "summary.md").unlink()
    api.fail, api.error, api.failures = "runs/10/jobs", error, 2
    api.paths = []
    retried, _ = cli(api)
    assert retried == clean
    assert sleeps == [2, 4]
    # Run 10 is in the "before" window only: two failed requests and one good one.
    assert sum("runs/10/jobs" in path for path in api.paths) == 3


def test_a_persistent_502_fails_after_the_last_attempt(cli, sleeps):
    api = Api({"a.yml": [run(10)]}, {10: [job(1, "01:00", "01:10")]})
    api.fail = "runs/10/jobs"
    code, err = cli(api)
    assert code == 1 and "no result" in err and "HTTP 502" in err
    assert sum("runs/10/jobs" in path for path in api.paths) == 5
    assert sleeps == [2, 4, 8, 16]
    assert err.count("retrying") == 4


@pytest.mark.parametrize(
    "error",
    [
        "gh: Bad credentials (HTTP 401)",
        "gh: Not Found (HTTP 404)",
        "gh: API rate limit exceeded for installation (HTTP 403)",
    ],
)
def test_a_lasting_error_is_tried_only_once(cli, sleeps, error):
    api = Api({"a.yml": [run(10)]})
    api.fail, api.error = "workflows/a.yml/runs", error
    code, err = cli(api)
    assert code == 1 and error in err
    assert len(api.paths) == 1 and sleeps == []


def test_an_unfinished_run_is_named(cli):
    api = Api({"a.yml": [run(10), run(4242, day=AFTER, status="in_progress", conclusion=None)]})
    code, err = cli(api)
    assert code == 1 and "4242" in err


@pytest.mark.parametrize(
    "args",
    [
        ("--before-start", "2026-12-17"),  # 6 days
        ("--after-start", "2026-12-25"),  # 6 days
        ("--before-start", "2026-12-23"),  # starts after its end
        ("--before-end", "2026-12-25"),  # overlaps the after window
        ("--workflows", "../secrets"),
    ],
)
def test_unusable_arguments_are_refused_before_any_request(cli, args):
    api = Api()
    code, _ = cli(api, *args)
    assert code and api.paths == []


def test_the_after_window_must_have_ended(cli):
    api = Api()
    code, _ = cli(api, now=datetime(2026, 12, 30, 23, 59, tzinfo=UTC))
    assert code and api.paths == []
    result, _ = cli(api, now=datetime(2026, 12, 31, tzinfo=UTC))
    assert result["windows"]["after"] == {"start": "2026-12-24", "end": "2026-12-30", "days": 7}


def test_the_event_option_selects_and_names_the_runs(cli):
    api = Api({"a.yml": [run(10, event="pull_request"), run(11)]})
    api.event = "pull_request"
    result, table = cli(api, "--event", "pull_request")
    assert result["event"] == "pull_request"
    assert result["workflows"]["a.yml"]["before"]["runs"] == 1
    assert table.startswith("## CI cadence of `pull_request` runs, before and after")
    assert "Only runs with the event `pull_request`" in table


def test_the_default_event_is_schedule(cli):
    result, table = cli(Api({"a.yml": [run(10)]}))
    assert result["event"] == "schedule"
    assert "Only runs with the event `schedule`" in table


def test_an_unknown_event_is_refused_before_any_request(cli):
    api = Api()
    code, _ = cli(api, "--event", "push")
    assert code and api.paths == []


def test_the_dispatch_input_reaches_the_script():
    workflow = yaml.safe_load((ROOT / ".github/workflows/measure-ci-cadence.yml").read_text())
    event = workflow["on"]["workflow_dispatch"]["inputs"]["event"]
    assert event["default"] == "schedule" and event["options"] == ["schedule", "pull_request"]
    step = next(s for s in workflow["jobs"]["measure"]["steps"] if s.get("name") == "Measure both windows")
    assert step["env"]["EVENT"] == "${{ inputs.event }}"
    assert '--event "$EVENT"' in step["run"]
    assert workflow["permissions"] == {"contents": "read", "actions": "read"}
