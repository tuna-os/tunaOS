#!/usr/bin/env python3
"""Report Renovate health for every repository of an organization.

Read-only. Everything comes from GitHub through `gh api`: the repository list,
Renovate's own issues and pull requests, and each repository's Renovate config.
It needs no token beyond one that can read the public repositories, such as the
GITHUB_TOKEN of a workflow. Private repositories that the token cannot see are
not in the report. See docs/DEPENDENCY-FRESHNESS.md.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone

BOT = "author:app/renovate"
PRESET = "local>tuna-os/.github"
PRESET_REPO = ".github"
CONFIG_PATHS = {
    "": ("renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json", ".renovaterc.json5"),
    ".github": ("renovate.json", "renovate.json5"),
}
# Renovate repeats this on every run with a release-age rule; it needs no action.
HARMLESS_PROBLEM = "releaseTimestamp"
STALL_DAYS = 14
ACTIVITY_DAYS = 30

HALTED, STALLED, UNCONFIGURED, WARNING, OK = "halted", "stalled", "not configured", "warning", "ok"
ORDER = (HALTED, STALLED, UNCONFIGURED, WARNING, OK)


class NotVisible(Exception):
    """The token may not read this path, which says nothing about its content."""


def gh(path: str, **params: str):
    cmd = ["gh", "api", "-X", "GET", path]
    for key, value in params.items():
        cmd += ["-f", f"{key}={value}"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return json.loads(proc.stdout)
    if "HTTP 404" in proc.stderr:
        return None
    if "HTTP 403" in proc.stderr and "rate limit" not in proc.stderr.lower():
        raise NotVisible(proc.stderr.strip())
    raise RuntimeError(f"gh api {path} failed: {proc.stderr.strip()}")


def search(kind: str, query: str, pause: float = 2.5) -> list[dict]:
    """All results of a search. A partial answer would read as health, so fail."""
    items: list[dict] = []
    page = 1
    while True:
        result = gh(f"search/{kind}", q=query, per_page="100", page=str(page))
        time.sleep(pause)  # search allows 30 requests a minute
        if result["incomplete_results"] or result["total_count"] > 1000:
            raise RuntimeError(f"search {query!r} is incomplete ({result['total_count']} results)")
        items += result["items"]
        if len(items) >= result["total_count"] or not result["items"]:
            return items
        page += 1


def read_config(org: str, repo: str) -> tuple[str, str]:
    """Return (state, text); state is "found", "missing" or "unknown"."""
    try:
        for folder, names in CONFIG_PATHS.items():
            listing = gh(f"repos/{org}/{repo}/contents{folder and '/' + folder}") or []
            for entry in listing:
                if entry["type"] == "file" and entry["name"] in names:
                    blob = gh(f"repos/{org}/{repo}/contents/{entry['path']}")
                    return "found", base64.b64decode(blob["content"]).decode("utf-8", "replace")
    except NotVisible:
        return "unknown", ""
    return "missing", ""


def collect(org: str, today: date) -> dict:
    repos = search("repositories", f"org:{org} fork:true")
    since = (today - timedelta(days=ACTIVITY_DAYS)).isoformat()
    data = {
        "repos": [
            {"name": r["name"], "archived": r["archived"], "fork": r["fork"]} for r in repos
        ],
        "open_prs": search("issues", f"org:{org} is:pr is:open {BOT}"),
        "recent_prs": search("issues", f"org:{org} is:pr {BOT} created:>={since}"),
        "issues": search("issues", f"org:{org} is:issue is:open {BOT}"),
        "configs": {},
    }
    for repo in data["repos"]:
        if not repo["archived"]:
            state, text = read_config(org, repo["name"])
            data["configs"][repo["name"]] = {"state": state, "text": text}
    return data


def repo_of(item: dict) -> str:
    return item["repository_url"].rsplit("/", 1)[-1]


def age_days(item: dict, today: date) -> int:
    return (today - date.fromisoformat(item["created_at"][:10])).days


def dashboard_problems(body: str) -> list[str]:
    """The faults Renovate itself prints on a Dependency Dashboard."""
    head = body.split("## Detected Dependencies")[0]
    found: list[str] = []
    section = ""
    for line in head.splitlines():
        line = line.lstrip("> ").strip()
        if line.startswith("## "):
            section = line[3:]
            if section in ("Errored", "Config Migration Needed"):
                found.append(section)
        elif section == "Repository Problems" and line.startswith("- "):
            if HARMLESS_PROBLEM not in line:
                found.append(re.sub(r"^\W*(WARN|ERROR):\s*", "", line[2:]))
        elif line.startswith("Renovate failed to look up"):
            names = re.findall(r"`([^`]+)`", line)
            found.append(f"{len(names) or 'some'} failed dependency lookup(s)")
    return list(dict.fromkeys(found))


def classify(data: dict, today: date, stall_days: int = STALL_DAYS) -> list[dict]:
    rows = []
    for repo in sorted(data["repos"], key=lambda r: r["name"].lower()):
        if repo["archived"]:
            continue
        name = repo["name"]
        open_prs = [p for p in data["open_prs"] if repo_of(p) == name]
        issues = [i for i in data["issues"] if repo_of(i) == name]
        recent = [p["created_at"][:10] for p in data["recent_prs"] if repo_of(p) == name]
        config = data["configs"].get(name, {"state": "unknown", "text": ""})

        onboarding = [p for p in open_prs if p["title"].endswith("Configure Renovate")]
        broken = [i for i in issues if i["title"].startswith("Action Required: Fix Renovate")]
        dashboard = next((i for i in issues if i["title"] == "Dependency Dashboard"), None)
        updates = [p for p in open_prs if p not in onboarding]
        stale = sorted(
            (p for p in updates if age_days(p, today) > stall_days), key=lambda p: p["number"]
        )

        status, reasons = OK, []

        def mark(level: str, reason: str) -> None:
            nonlocal status
            reasons.append(reason)
            status = min(status, level, key=ORDER.index)

        for issue in broken:
            mark(HALTED, f"config error, `{name}#{issue['number']}`")
        for pr in onboarding:
            mark(HALTED, f"never onboarded, `{name}#{pr['number']}` open {age_days(pr, today)} days")
        if stale:
            oldest = max(age_days(p, today) for p in stale)
            numbers = ", ".join(f"#{p['number']}" for p in stale)
            mark(STALLED, f"{len(stale)} PR(s) open over {stall_days} days, oldest {oldest}: `{numbers}`")
        if config["state"] == "missing" and not (dashboard or open_prs or recent):
            # Renovate skips forks unless a config asks for them.
            if not repo["fork"]:
                mark(UNCONFIGURED, "no Renovate config")
        elif config["state"] == "found" and name != PRESET_REPO and PRESET not in config["text"]:
            mark(WARNING, "config does not extend the org preset")
        for problem in dashboard_problems((dashboard or {}).get("body") or ""):
            mark(WARNING, problem.replace("`", "'"))

        rows.append(
            {
                "repo": name,
                "fork": repo["fork"],
                "status": status,
                "reasons": reasons,
                "config": config["state"],
                "open": len(updates),
                "last_pr": max(recent, default=""),
            }
        )
    return rows


def needs_action(rows: list[dict]) -> bool:
    return any(r["status"] in (HALTED, STALLED) for r in rows)


def render(rows: list[dict], data: dict, today: date, stall_days: int = STALL_DAYS) -> str:
    counts = ", ".join(f"{sum(r['status'] == s for r in rows)} {s}" for s in ORDER)
    out = [
        f"Measured {today.isoformat()}. {len(rows)} active repositories: {counts}.",
        "",
        "- **halted**: Renovate cannot propose updates (config error, or never onboarded).",
        f"- **stalled**: an update PR has been open more than {stall_days} days.",
        "- **not configured**: not a fork, and no Renovate config or activity.",
        "- **warning**: Renovate runs, but reports a fault or skips the org preset.",
        "",
        "| Repository | Status | Open PRs | Last new PR | Why |",
        "|---|---|---:|---|---|",
    ]
    last_none = f"none in {ACTIVITY_DAYS} days"
    for row in sorted(rows, key=lambda r: (ORDER.index(r["status"]), r["repo"].lower())):
        name = row["repo"] + (" (fork)" if row["fork"] else "")
        why = "; ".join(row["reasons"]).replace("|", "/")
        out.append(
            f"| {name} | {row['status']} | {row['open']} | {row['last_pr'] or last_none} | {why} |"
        )
    unknown = [r["repo"] for r in rows if r["config"] == "unknown"]
    if unknown:
        out += ["", f"Config not readable with this token: {', '.join(unknown)}."]
    archived = sorted(r["name"] for r in data["repos"] if r["archived"])
    if archived:
        out += ["", f"Archived, not checked: {', '.join(archived)}."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--org", default="tuna-os")
    parser.add_argument("--stall-days", type=int, default=STALL_DAYS)
    parser.add_argument("--output", help="write the report here instead of stdout")
    parser.add_argument(
        "--verdict", help="write 'action' or 'clear' here: does any repository need a person?"
    )
    args = parser.parse_args(argv)

    today = datetime.now(timezone.utc).date()
    data = collect(args.org, today)
    rows = classify(data, today, args.stall_days)
    if not rows:
        print("no active repository found; refusing to report", file=sys.stderr)
        return 1
    report = render(rows, data, today, args.stall_days)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(report)
    else:
        sys.stdout.write(report)
    if args.verdict:
        with open(args.verdict, "w", encoding="utf-8") as fh:
            fh.write("action\n" if needs_action(rows) else "clear\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
