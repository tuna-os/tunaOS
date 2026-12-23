#!/usr/bin/env python3
"""Write docs/build-health.json, the feed behind https://tunaos.org/build-health.

The verdicts come from docs/matrix-provenance.json, so run
scripts/gen-matrix-status.py first. Run metadata (attempt, commit, times) comes
from the Actions API through `gh`. When a run cannot be read, its row has no
attempt and the feed says that the source is unavailable.

The Worker in tuna-os/docs (src/data/build-health.mjs) answers 503 unless the
feed names exactly the targets in its copy of schemas/build-health-required.json,
with the same coverage digest. scripts/contracts/targets.py writes that file from
tunaos.toml. Change the list and the two schemas together with tuna-os/docs.

No row is "healthy". The Worker accepts that word only with a signed package
receipt and matching image digests, and nothing here collects those. A promoted
image is "unknown" with a reason. It becomes "stale" after 48 hours, or after
the weekly window of the matrix board when tunaos.toml builds it once a week.

Usage:
    scripts/gen-build-health.py [--output PATH]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matrix_evaluator
from contracts.targets import CPU_BASELINES, load_matrix, scheduled_platforms
from lib import tunaos_config
from lib.gh import gh_json

ROOT = Path(__file__).resolve().parents[1]
PROVENANCE = ROOT / "docs" / "matrix-provenance.json"
COVERAGE = ROOT / "schemas" / "build-health-required.json"
OUTPUT = ROOT / "docs" / "build-health.json"
REPO = "tuna-os/tunaOS"
RUN_URL = re.compile(rf"https://github\.com/{REPO}/actions/runs/([1-9]\d*)\Z")
# The Worker refuses any other build limit, and a feed limit above one day.
BUILD_SECONDS = 172800
FEED_SECONDS = 86400
# matrix-status scores a cell that is built once a week against this window.
WEEKLY_SECONDS = matrix_evaluator.WEEKLY_SLA_DAYS * 86400
# The keys of `tested_digest`. amd64 and amd64/v2 are two images of one tag.
ARCHITECTURES = {platform.removeprefix("linux/") for platform in CPU_BASELINES}


def fetch_runs(cells: dict) -> dict[str, dict]:
    """run URL -> Actions metadata for each build run; unreadable runs are absent."""
    runs = {}
    for url in sorted({cell["builds"]["run"] for cell in cells.values()}):
        match = RUN_URL.match(url)
        if match:
            run = gh_json(["api", f"repos/{REPO}/actions/runs/{match[1]}"])
            if run:
                runs[url] = run
    return runs


def attempt_record(verdict: str, url: str, run: dict) -> dict:
    return {
        "identity": {
            "repository": REPO,
            "workflow": run["path"].split("@", 1)[0],
            "runId": run["id"],
            "runAttempt": run["run_attempt"],
            "sourceRevision": run["head_sha"],
            "startedAt": run["run_started_at"],
        },
        "status": "success" if verdict == "pass" else "failed",
        "imageDigest": None,
        "measuredAt": run["updated_at"],
        "evidence": [{"url": url}],
    }


def verdict_of(record: dict) -> str:
    """The verdict of an axis record. A new word must not read as "untested"."""
    verdict = record.get("verdict", "untested")
    if verdict not in ("pass", "fail", "untested"):
        raise ValueError(f"matrix-provenance.json has an unknown verdict: {verdict!r}")
    return verdict


def names_architecture(record: dict) -> bool:
    return not ARCHITECTURES.isdisjoint(record.get("tested_digest", {}))


def axis_status(record: dict, arch: str) -> str:
    """The axis verdict for one architecture. A test covers only what it booted.

    A record that names no known architecture cannot prove a pass, but its
    failure is real, so it counts for each architecture of the cell.
    """
    verdict = verdict_of(record)
    if verdict == "untested":
        return "unknown"
    if not names_architecture(record):
        return "fail" if verdict == "fail" else "unknown"
    if arch not in record["tested_digest"]:
        return "unknown"
    return "stale" if record.get("downgrade_reason") else verdict


def failure_reason(record: dict, text: str) -> str:
    if names_architecture(record):
        return text
    return f"{text}; its record does not name the architecture"


def evaluate(target: dict, cell: dict, scheduled: bool, runs: dict, now: dt.datetime,
             weekly: bool) -> dict:
    """The feed row of one required target."""
    row = {
        "target": target, "required": True, "scheduled": scheduled,
        "latestAttempt": None, "lastVerifiedPublication": None,
        "packageReadiness": {"status": "unknown", "measuredAt": None, "evidence": []},
        "contractStatus": "unknown", "status": "missing", "reasons": [], "measuredAt": None,
    }
    if not scheduled:
        row["reasons"].append("The build matrix does not schedule this platform")
        return row

    arch = target["platform"].removeprefix("linux/")
    builds, boots, desktop = (cell.get(axis, {}) for axis in ("builds", "boots", "desktop"))
    row["contractStatus"] = axis_status(desktop, arch)
    built = verdict_of(builds)
    if built != "untested":
        run = runs.get(builds["run"])
        # `created_at` does not move when somebody reruns one job of the run,
        # so a rerun of another cell cannot make this result look new.
        created = run["created_at"] if run else builds["date"] + "T00:00:00Z"
        if run:
            row["latestAttempt"] = attempt_record(built, builds["run"], run)
            row["measuredAt"] = created
        else:
            row["reasons"].append("The metadata of the build run was not readable")
        age = (now - dt.datetime.fromisoformat(created)).total_seconds()
        if built == "pass" and age > (WEEKLY_SECONDS if weekly else BUILD_SECONDS):
            row["status"] = "stale"
            row["reasons"].append(f"The last build result is from {builds['date']}")
        elif built == "pass":
            row["status"] = "unknown"
            row["reasons"].append("The image was promoted; no package receipt confirms its supply")
        if weekly:
            row["reasons"].append(
                "This image is built once a week; its result is current for "
                f"{matrix_evaluator.WEEKLY_SLA_DAYS} days")
    else:
        row["reasons"].append("No recent run built this image")

    # A failure outranks every weaker status.
    failures = []
    if built == "fail":
        failures.append("The build or its gate failed")
    if axis_status(boots, arch) == "fail":
        failures.append(failure_reason(boots, "The boot test failed"))
    if row["contractStatus"] == "fail":
        failures.append(failure_reason(desktop, "The desktop contract failed"))
    if failures:
        row["status"] = "failed"
        row["reasons"] = failures + row["reasons"]
    return row


def build_feed(provenance: dict, coverage: dict, config: dict, runs: dict,
               now: dt.datetime, revision: str, weekly: dict[str, set[str]]) -> dict:
    cells = provenance["cells"]
    platforms = scheduled_platforms(config)
    targets = []
    for required in coverage["targets"]:
        target = required["target"]
        name = f"{target['variant']}:{target['flavor']}"
        scheduled = target["platform"] in platforms.get(name, set())
        targets.append(evaluate(target, cells.get(name, {}), scheduled, runs, now,
                                target["flavor"] in weekly.get(target["variant"], set())))

    wanted = {cell["builds"]["run"] for cell in cells.values() if cell["builds"]["run"]}
    sources = [
        ("matrix-provenance", REPO, "available"),
        ("github-actions-runs", REPO, "available" if wanted <= runs.keys() else "unavailable"),
        ("package-receipts", "tuna-os/tunaos-packages", "unavailable"),
    ]
    return {
        "schemaVersion": 1,
        "kind": "build-health",
        "generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sourceRevision": revision,
        "coverageDigest": coverage["coverageDigest"],
        "collection": {
            "status": "degraded",
            "sources": [{"id": name, "repository": repository, "status": status, "evidence": []}
                        for name, repository, status in sources],
        },
        "freshnessPolicy": {"buildSeconds": BUILD_SECONDS, "feedSeconds": FEED_SECONDS},
        "targets": targets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the build-health feed.")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
    runs = fetch_runs(provenance["cells"])
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    feed = build_feed(provenance, coverage, load_matrix(), runs, now, revision,
                      tunaos_config.weekly_cells(tunaos_config.load()))
    args.output.write_text(json.dumps(feed, indent=1) + "\n", encoding="utf-8")
    print(f"{args.output}: {len(feed['targets'])} targets, {len(runs)} runs read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
