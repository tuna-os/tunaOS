#!/usr/bin/env python3
"""Compare what workflow runs cost before and after a CI change.

.github/workflows/measure-ci-cadence.yml runs this by hand for #5856 (scheduled
runs, the default) and #5857 (`--event pull_request`). It only
reads the Actions API, through `gh api`. The defaults are the 7 days before and
the 7 days after 2026-12-23, the day #6108 merged; that day is in neither
window.

Every number comes from a complete reading. A failed request, a listing shorter
than its total_count or a run that has not completed ends the script with exit
status 1, and nothing is printed to stdout or written. A transient server or
network error is retried a bounded number of times first.

A job counts towards minutes, slots and wall time only when it ran. GitHub
gives a job that was cancelled in the queue timestamps that span its wait, so a
job without a runner is not counted there unless it succeeded.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

PER_PAGE = 100
MAX_PAGES = 100
MIN_DAYS = 7
ATTEMPTS = 5
# What `gh api` writes for a server or network error that a later attempt can
# pass. 401, 404 and a rate-limit 403 do not match: they are not retried.
TRANSIENT = re.compile(
    r"HTTP 50[0234]\b|i/o timeout|TLS handshake timeout|timed out|Client\.Timeout|connection reset"
    r"|stream error:|http2: (?:client connection lost|server sent GOAWAY)|unexpected EOF"
)
FAILED = ("failure", "timed_out", "startup_failure")
WORKFLOWS = "build-sailfin.yml,build-yellowfin.yml,build-skipjack.yml,desktop-contract-sweep.yml,daily-verify.yml"
EVENTS = ("schedule", "pull_request")
NOTES = """\
- Only runs with the event `{event}`, created in the window (UTC, both days inclusive), and all their attempts.
- Job-minutes: run time of the jobs that ran, divided by the days in the window. Skipped jobs and jobs that never started count as zero.
- Jobs/run: skipped jobs are excluded.
- Peak slots: the most jobs that ran at the same time. It covers only the workflows in this table, not the whole organization.
- Wall time: observed, from the first job start to the last job end of a run, including any wait before a new attempt. It stands for the "wall critical path" in the issue.
- Failure rate: runs that concluded `failure`, `timed_out` or `startup_failure`, out of all completed runs. A run has the conclusion of its last attempt. Cancelled runs are in the total and also have their own column.
"""


class ApiError(RuntimeError):
    pass


def get_page(path: str, page: int) -> dict:
    url = f"{path}&per_page={PER_PAGE}&page={page}"
    for attempt in range(1, ATTEMPTS + 1):
        result = subprocess.run(["gh", "api", url], capture_output=True, text=True, check=False)
        if result.returncode == 0:
            break
        error = (result.stderr or result.stdout).strip() or "gh api failed"
        if attempt == ATTEMPTS or not TRANSIENT.search(result.stderr):
            raise ApiError(f"{url}: {error}")
        wait = 2**attempt
        print(f"retrying {url} in {wait}s (attempt {attempt} of {ATTEMPTS} failed): {error}", file=sys.stderr)
        time.sleep(wait)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ApiError(f"{url}: the response is not JSON: {exc}") from exc


def paged(path: str, key: str) -> list[dict]:
    """Every item of a listing, or ApiError when it cannot be read in full."""
    items: dict[int, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        body = get_page(path, page)
        if key not in body or "total_count" not in body:
            raise ApiError(f"{path}: no {key} or total_count in the response")
        items.update((item["id"], item) for item in body[key])
        if len(body[key]) < PER_PAGE:
            break
    if len(items) != body["total_count"]:
        raise ApiError(f"{path}: read {len(items)} of {body['total_count']} {key}")
    return list(items.values())


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def event_runs(repo: str, workflow: str, event: str, start: date, end: date) -> list[dict]:
    created = quote(f"{start}T00:00:00Z..{end}T23:59:59Z", safe="")
    path = f"repos/{repo}/actions/workflows/{workflow}/runs?event={event}&created={created}"
    runs = [
        run
        for run in paged(path, "workflow_runs")
        if run["event"] == event and start <= parse_time(run["created_at"]).date() <= end
    ]
    for run in runs:
        if run["status"] != "completed":
            raise ApiError(f"{workflow}: run {run['id']} is {run['status']}, not completed")
    return runs


def run_jobs(repo: str, run_id: int) -> list[dict]:
    """The jobs of every attempt, without the skipped ones.

    A job that an attempt lists again with the same runner and times is the
    same execution, so it is kept once.
    """
    executions = {}
    for job in paged(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=all", "jobs"):
        if job["status"] != "completed":
            raise ApiError(f"run {run_id}: job {job['id']} is {job['status']}, not completed")
        if job["conclusion"] == "skipped":
            continue
        ran = job.get("runner_id") or job.get("runner_name")
        same = (job["name"], job["started_at"], job["completed_at"], job.get("runner_name"))
        executions.setdefault(same if ran else job["id"], job)
    return list(executions.values())


def interval(job: dict) -> tuple[datetime, datetime] | None:
    """When the job held a runner, or None when it never started."""
    if not (job.get("runner_id") or job.get("runner_name")) and job["conclusion"] != "success":
        return None
    if not job["started_at"] or not job["completed_at"]:
        raise ApiError(f"job {job['id']} ran but has no start or end time")
    start, end = parse_time(job["started_at"]), parse_time(job["completed_at"])
    return start, max(start, end)


def peak(intervals: list[tuple[datetime, datetime]]) -> int:
    # -1 sorts before +1, so an end at the instant of a start does not overlap.
    events = sorted([(start, 1) for start, _ in intervals] + [(end, -1) for _, end in intervals])
    running = highest = 0
    for _, change in events:
        running += change
        highest = max(highest, running)
    return highest


def measure(runs: list[tuple[dict, list[dict]]], days: int) -> dict:
    """The figures for (run, jobs) pairs; a ratio without a denominator is None."""
    per_run = [[span for job in jobs if (span := interval(job))] for _, jobs in runs]
    spans = [span for run_spans in per_run for span in run_spans]
    walls = [
        (max(end for _, end in run_spans) - min(start for start, _ in run_spans)).total_seconds() / 60
        for run_spans in per_run
        if run_spans
    ]
    minutes = sum((end - start).total_seconds() for start, end in spans) / 60
    failed = sum(run["conclusion"] in FAILED for run, _ in runs)
    count = len(runs)
    return {
        "runs": count,
        "completed_runs": count,  # event_runs refuses any other run
        "failed_runs": failed,
        "cancelled_runs": sum(run["conclusion"] == "cancelled" for run, _ in runs),
        "failure_rate": failed / count if count else None,
        "job_minutes": round(minutes, 2),
        "job_minutes_per_day": round(minutes / days, 2),
        "jobs_per_run": round(sum(len(jobs) for _, jobs in runs) / count, 2) if count else None,
        "peak_concurrent_jobs": peak(spans),
        "wall_minutes_median": round(statistics.median(walls), 2) if walls else None,
        "wall_minutes_max": round(max(walls), 2) if walls else None,
    }


def markdown(result: dict) -> str:
    def number(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.1f}"

    windows = result["windows"]
    event = result["event"]
    title = "Scheduled CI cadence" if event == "schedule" else f"CI cadence of `{event}` runs"
    lines = [
        f"## {title}, before and after",
        "",
        *(f"- {name.capitalize()}: {w['start']} to {w['end']} ({w['days']} days)" for name, w in windows.items()),
        "",
        (
            "| Workflow | Window | Runs | Job-min/day | Jobs/run | Peak slots "
            "| Wall time median (min) | Wall time max (min) | Failure rate | Cancelled runs |"
        ),
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, sides in [*((f"`{w}`", s) for w, s in result["workflows"].items()), ("**All**", result["total"])]:
        for name in windows:
            s = sides[name]
            rate = "n/a"
            if s["failure_rate"] is not None:
                rate = f"{s['failed_runs']}/{s['completed_runs']} ({s['failure_rate']:.1%})"
            cells = [
                label,
                name,
                s["runs"],
                number(s["job_minutes_per_day"]),
                number(s["jobs_per_run"]),
                s["peak_concurrent_jobs"],
                number(s["wall_minutes_median"]),
                number(s["wall_minutes_max"]),
                rate,
                s["cancelled_runs"],
            ]
            lines.append(f"| {' | '.join(map(str, cells))} |")
    return "\n".join([*lines, "", NOTES.format(event=event)])


def parse_args(argv: list[str] | None, now: datetime) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name, default in (
        ("before-start", "2026-12-16"),
        ("before-end", "2026-12-22"),
        ("after-start", "2026-12-24"),
        ("after-end", "2026-12-30"),
    ):
        parser.add_argument(f"--{name}", type=date.fromisoformat, default=default, help="UTC date, inclusive")
    parser.add_argument("--workflows", default=WORKFLOWS, help="comma-separated workflow file names")
    parser.add_argument("--event", choices=EVENTS, default=EVENTS[0], help="count only runs of this event")
    parser.add_argument("--output", required=True, help="path of the JSON result")
    args = parser.parse_args(argv)

    args.windows = {
        "before": (args.before_start, args.before_end),
        "after": (args.after_start, args.after_end),
    }
    for name, (start, end) in args.windows.items():
        if end < start:
            parser.error(f"the {name} window ends ({end}) before it starts ({start})")
        if (end - start).days + 1 < MIN_DAYS:
            parser.error(f"the {name} window {start} to {end} is shorter than {MIN_DAYS} days")
    if args.before_end >= args.after_start:
        parser.error("the before window must end before the after window starts")
    if now.astimezone(UTC).date() < args.after_end + timedelta(days=1):
        parser.error(f"the after window has not ended yet: {args.after_end} is not over in UTC")

    args.workflows = list(dict.fromkeys(name.strip() for name in args.workflows.split(",")))
    for name in args.workflows:
        if not re.fullmatch(r"[\w-][\w.-]*\.ya?ml", name):
            parser.error(f"not a workflow file name: {name!r}")
    return args


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    args = parse_args(argv, now or datetime.now(UTC))
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        print("GITHUB_REPOSITORY is not set (expected owner/name)", file=sys.stderr)
        return 1

    result = {"repository": repo, "event": args.event, "windows": {}, "workflows": {name: {} for name in args.workflows}, "total": {}}
    try:
        for side, (start, end) in args.windows.items():
            days = (end - start).days + 1
            result["windows"][side] = {"start": str(start), "end": str(end), "days": days}
            everything = []
            for workflow in args.workflows:
                runs = [(run, run_jobs(repo, run["id"])) for run in event_runs(repo, workflow, args.event, start, end)]
                result["workflows"][workflow][side] = measure(runs, days)
                everything += runs
            result["total"][side] = measure(everything, days)
    except ApiError as exc:
        print(f"could not read {repo} in full; no result: {exc}", file=sys.stderr)
        return 1

    table = markdown(result)
    with open(args.output, "w") as handle:
        handle.write(json.dumps(result, indent=2) + "\n")
    print(table)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as handle:
            handle.write(table + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
