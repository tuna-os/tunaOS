#!/usr/bin/env python3
"""Is every gate and scheduled workflow switched on, and has it run lately?

scripts/check-ci-contract.py proves from the YAML that a gate is declared and
that its cron is frequent enough. It cannot see that GitHub has the workflow
disabled. bootc-lifecycle.yml was `disabled_manually` from 2026-10-15 to
2026-12-22 and nothing reported it: a workflow that never runs never fails,
and scheduled-failure-alert.yml only hears about completed runs (#5965).

This reads live state from the Actions API. Checked are the workflows under
`gates:` in .github/green-criteria.yml and every workflow with a `schedule:`:

  * its state is `active`;
  * its newest scheduled run is not older than the smallest
    `freshness_sla_days` of the criteria it gates, or twice its cron interval
    when it gates none. A reusable gate has no schedule and gets only the
    state check. With no scheduled run yet, the same limit counts from when
    the `schedule:` trigger reached the default branch (#6603).

.github/gate-liveness-exceptions.yml excuses a workflow until a date, with a
reason. An expired exception is a violation again.

Usage:
  scripts/check-gate-liveness.py                 # report; needs `gh`
  scripts/check-gate-liveness.py --sync-issues   # also open and close issues

One open issue per workflow, closed when the workflow is healthy again. The
exit status is 0 whenever the check ran: the issue is the alert. An API error
that outlasts the retries is a failure, never a finding.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS = ROOT / ".github" / "gate-liveness-exceptions.yml"
TITLE_PREFIX, TITLE_SUFFIX = "[ci] ", " is disabled or overdue"
LABEL = "ci-failure"

_spec = importlib.util.spec_from_file_location(
    "check_ci_contract", ROOT / "scripts" / "check-ci-contract.py")
contract = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(contract)


@dataclass(frozen=True)
class Subject:
    path: str
    name: str
    scheduled: bool
    limit_days: float | None  # None: no schedule, only the state is checked


def subjects(workflows: dict[str, dict], criteria: list[dict]) -> list[Subject]:
    limits: dict[str, float] = {}
    for criterion in criteria:
        for gate in criterion.get("gates") or []:
            sla = float(criterion["freshness_sla_days"])
            path = gate["workflow"]
            limits[path] = min(sla, limits.get(path, sla))
    out = []
    for path, doc in sorted(workflows.items()):
        crons = [e["cron"] for e in contract.triggers(doc).get("schedule") or []]
        if not crons and path not in limits:
            continue
        limit = None
        if crons:
            limit = limits.get(path, 2 * min(map(contract.cron_max_gap_days, crons)))
        out.append(Subject(path, doc.get("name") or path, bool(crons), limit))
    return out


def load_exceptions(path: Path = EXCEPTIONS) -> dict[str, dict]:
    """workflow path -> {reason, expires}. An incomplete entry is an error."""
    out = {}
    for entry in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("exceptions") or []:
        if not str(entry.get("reason") or "").strip() or not isinstance(entry.get("expires"), date):
            raise ValueError(f"{path.name}: {entry.get('workflow')!r} needs a reason and an "
                             "expires date (YYYY-MM-DD)")
        out[entry["workflow"]] = entry
    return out


def problem(subject: Subject, state: str | None, since: datetime | None,
            last: datetime | None, now: datetime) -> str:
    """What is wrong with one workflow, or "" when it is healthy."""
    if state is None:
        return "GitHub Actions does not list this workflow"
    if state != "active":
        return f"its state is `{state}`" + (f"; the last scheduled run was {last:%Y-%m-%d}"
                                            if last else "")
    if not subject.scheduled:
        return ""
    limit = subject.limit_days
    if last is None:
        # A new schedule has no run until its first cron.
        if since and (now - since).total_seconds() <= limit * 86400:
            return ""
        return "it is active and has a schedule, but has no scheduled run"
    age = (now - last).total_seconds() / 86400
    if age > limit:
        return (f"the last scheduled run was {last:%Y-%m-%d}, {age:.0f} days ago; "
                f"the limit is {limit:g} days")
    return ""


def evaluate(found: list[Subject], states: dict[str, dict], runs: dict[str, datetime | None],
             exceptions: dict[str, dict], now: datetime,
             added: dict[str, datetime] | None = None,
             ) -> tuple[dict[str, tuple[Subject, str]], list[str]]:
    """(violations by workflow name, notes about excused workflows)."""
    violations, notes = {}, []
    for subject in found:
        live = states.get(subject.path) or {}
        since = (added or {}).get(subject.path) or live.get("created")
        why = problem(subject, live.get("state"), since, runs.get(subject.path), now)
        excuse = exceptions.get(subject.path)
        if excuse and not why:
            notes.append(f"{subject.name}: healthy; remove its exception")
        elif excuse and now.date() <= excuse["expires"]:
            notes.append(f"{subject.name}: {why}. Excused until {excuse['expires']}: "
                         f"{excuse['reason']}")
        elif why:
            if excuse:
                why += (f". Its exception expired on {excuse['expires']} "
                        f"(reason given: {excuse['reason']})")
            violations[subject.name] = (subject, why)
    return violations, notes


# ── GitHub ─────────────────────────────────────────────────────────────────

def gh(args: list[str], sleep=time.sleep) -> str:
    for attempt in range(4):
        got = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
        if got.returncode == 0:
            return got.stdout
        # Only a read is safe to repeat.
        if args[0] != "api" or attempt == 3:
            break
        sleep(5 * (attempt + 1))
    raise RuntimeError(f"gh {' '.join(args[:3])} failed: {got.stderr.strip()[:300]}")


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def live_states(repo: str) -> dict[str, dict]:
    out = gh(["api", "--paginate", f"repos/{repo}/actions/workflows?per_page=100",
              "--jq", ".workflows[] | {path, state, created_at}"])
    rows = [json.loads(line) for line in out.splitlines() if line.strip()]
    if not rows:
        raise RuntimeError("the Actions API listed no workflows")
    return {r["path"]: {"state": r["state"], "created": moment(r["created_at"])} for r in rows}


def last_scheduled(repo: str, path: str) -> datetime | None:
    out = gh(["api", f"repos/{repo}/actions/workflows/{Path(path).name}/runs"
                     "?event=schedule&per_page=1",
              "--jq", ".workflow_runs[0].created_at // empty"]).strip()
    return moment(out) if out else None


def scheduled_since(repo: str, path: str, cutoff: datetime) -> datetime | None:
    """When the `schedule:` trigger of `path` reached the default branch.

    Walks the file's commits, newest first, and stops at the first one without
    a schedule or at the first scheduled one that landed before `cutoff`.
    """
    out = gh(["api", f"repos/{repo}/commits?path={path}&per_page=100",
              "--jq", ".[] | {sha, date: .commit.committer.date}"])
    since = None
    for row in (json.loads(line) for line in out.splitlines() if line.strip()):
        try:
            text = gh(["api", f"repos/{repo}/contents/{path}?ref={row['sha']}",
                       "-H", "Accept: application/vnd.github.raw+json"])
        except RuntimeError as error:
            if "HTTP 404" not in str(error):
                raise
            break  # this commit removed the file
        if "schedule" not in contract.triggers(yaml.safe_load(text)):
            break
        # A commit can be much older than its merge.
        merged = gh(["api", f"repos/{repo}/commits/{row['sha']}/pulls", "--jq",
                     "[.[] | select(.base.ref == .base.repo.default_branch) "
                     "| .merged_at | values] | min // empty"]).strip()
        since = moment(merged or row["date"])
        if since <= cutoff:
            break
    return since


def sync_issues(violations: dict[str, tuple[Subject, str]], repo: str, run_url: str) -> None:
    listed = json.loads(gh(["issue", "list", "--repo", repo, "--state", "open", "--label", LABEL,
                            "--limit", "500", "--json", "number,title"]))
    existing = {i["title"]: i["number"] for i in listed
                if i["title"].startswith(TITLE_PREFIX) and i["title"].endswith(TITLE_SUFFIX)}
    wanted = {f"{TITLE_PREFIX}{name}{TITLE_SUFFIX}": row for name, row in violations.items()}
    for title, number in existing.items():
        if title not in wanted:
            gh(["issue", "close", str(number), "--repo", repo, "--comment",
                f"This workflow is active and has a recent scheduled run again. Check: {run_url}"])
    for title, (subject, why) in wanted.items():
        if title in existing:
            continue
        gh(["issue", "create", "--repo", repo, "--title", title, "--label", LABEL, "--body",
            f"`{subject.path}`: {why}.\n\n"
            "Nothing else reports this, because a workflow that does not run cannot fail.\n\n"
            "Re-enable the workflow, delete it, or add it to "
            "`.github/gate-liveness-exceptions.yml` with a reason and an expiry date.\n\n"
            f"Found by `scripts/check-gate-liveness.py` in {run_url}. "
            "The next healthy check closes this issue."])


def report(violations: dict[str, tuple[Subject, str]], notes: list[str], total: int) -> str:
    lines = ["### Gate liveness", "",
             f"{total} gated or scheduled workflows checked, {len(violations)} not running."]
    lines += [f"- **{name}** (`{s.path}`): {why}" for name, (s, why) in violations.items()]
    lines += [f"- {note}" for note in notes]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "tuna-os/tunaOS"))
    parser.add_argument("--sync-issues", action="store_true")
    parser.add_argument("--run-url", default="a local run")
    args = parser.parse_args(argv)
    found = subjects(contract.load_workflows(), contract.load_criteria())
    exceptions = load_exceptions()
    states = live_states(args.repo)
    runs = {s.path: last_scheduled(args.repo, s.path)
            for s in found if s.scheduled and s.path in states}
    now = datetime.now(UTC)
    added = {}
    for s in found:
        live = states.get(s.path) or {}
        if s.scheduled and live.get("state") == "active" and runs[s.path] is None:
            cutoff = now - timedelta(days=s.limit_days)
            if live["created"] < cutoff:  # a newer workflow is excused anyway
                added[s.path] = scheduled_since(args.repo, s.path, cutoff)
    violations, notes = evaluate(found, states, runs, exceptions, now, added)
    text = report(violations, notes, len(found))
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    if args.sync_issues:
        sync_issues(violations, args.repo, args.run_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
