#!/usr/bin/env python3
"""Generate the weekly boot screenshot report.

Replaces the inline bash that used to live in
.github/workflows/weekly-boot-report.yml. The Python version exists because
this version of the report fans out across:

  - .github/build-config.yml         — for the live (variant, flavor) matrix
  - workflow artifacts                — to fetch each boot screenshot
  - workflow runs (Build, iso-e2e)    — to embed pass/fail status
  - the published OCI images          — to extract /usr/share/tunaos/missing-on-*
  - the `screenshots` branch          — to commit images + diff vs last week
  - GitHub Issues                     — to publish the final report

That's six APIs and a lot of branching; bash was getting hard to read.

This script is meant to be invoked by the workflow itself. It uses the
GitHub CLI for all API access (matches every other workflow in the repo)
and writes the final markdown to stdout for the workflow to capture.

Inputs (env):
  GH_TOKEN            — already populated by actions/checkout
  GITHUB_REPOSITORY   — e.g. tuna-os/tunaos
  GITHUB_RUN_ID       — passed-through for the report footer
  REPORT_DATE         — YYYY-MM-DD (defaults to today UTC)
  TODAY_BRANCH        — branch in `screenshots` where today's PNGs land
                        (defaults to "boot/${REPORT_DATE}")
  PREVIOUS_BRANCH     — optional; if set, screenshots are SHA-compared
                        against the same combo there for change detection
"""

from __future__ import annotations

import base64
import dataclasses
import datetime as dt
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from typing import Iterable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from lib import tunaos_config


REPO = os.environ["GITHUB_REPOSITORY"]
REPO_OWNER = REPO.split("/", 1)[0]
TODAY = os.environ.get("REPORT_DATE") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
TODAY_BRANCH_PATH = os.environ.get("TODAY_BRANCH", f"boot/{TODAY}")
PREVIOUS_BRANCH_PATH = os.environ.get("PREVIOUS_BRANCH", "")

# Age thresholds for the staleness flag. Tuned for the weekly cadence — a
# screenshot from yesterday is fine, one from last month is suspect.
FRESH_DAYS = 7
STALE_DAYS = 30

# ISO boot evidence is uploaded by reusable-build-artifacts.yml as
# e2e-<variant>-<flavor>-<safeplatform>. The artifact holds 00-boot.png and
# 10-ready.png; the old <variant>-<flavor>-boot-screenshot artifact and its
# screenshot.png retired with the reusable artifact pipeline (5339b128a).
ISO_SCREENSHOT_FILE = "10-ready.png"
ISO_ARTIFACT_PLATFORMS = ("linux/amd64", "linux/arm64")


# ── Helpers ─────────────────────────────────────────────────────────────────


def gh(*args, **kwargs) -> subprocess.CompletedProcess[str]:
    """Run `gh <args>` and return the result. Caller checks rc.

    The API intermittently answers 5xx (the Actions jobs endpoint 502s under
    load). One failed call would otherwise render a real boot result as `❓`
    for the rest of the report, so retry transient failures with backoff.

    Pass `text=False` for binary payloads (artifact zips); they are returned
    as bytes and must not be decoded through the locale.
    """
    kwargs.setdefault("text", True)
    attempts = 4
    result: subprocess.CompletedProcess | None = None
    for attempt in range(attempts):
        result = subprocess.run(
            ["gh", *args],
            capture_output=True,
            **kwargs,
        )
        if result.returncode == 0:
            return result
        stderr = result.stderr or ""
        if not isinstance(stderr, str):
            stderr = stderr.decode("utf-8", "replace")
        transient = any(
            marker in stderr
            for marker in ("HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504",
                           "Server Error", "timeout", "connection reset")
        )
        if not transient or attempt == attempts - 1:
            return result
        time.sleep(2 ** attempt)
    return result


def gh_json(*args) -> object:
    """Like gh() but parses stdout as JSON, raises on non-zero."""
    result = gh(*args)
    result.check_returncode()
    return json.loads(result.stdout)


def age_marker(timestamp: str | None) -> tuple[str, str]:
    """Return (emoji, age-string) for a screenshot timestamp.

    Inputs are RFC3339 strings from the GitHub API. Outputs:
       ✅  ≤ 7 days       — fresh, no concern
       ⚠️  8–30 days      — getting stale, flag visibly
       ❌  > 30 days      — way too old, gate the publish UI
       ❓  None / parse-failure — never built
    """
    if not timestamp or timestamp == "N/A":
        return "❓", "never"
    try:
        ts = dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return "❓", timestamp
    now = dt.datetime.now(dt.timezone.utc)
    days = (now - ts).days
    if days <= FRESH_DAYS:
        emoji = "✅"
    elif days <= STALE_DAYS:
        emoji = "⚠️"
    else:
        emoji = "❌"
    if days <= 0:
        return emoji, "today"
    if days == 1:
        return emoji, "1 day"
    return emoji, f"{days} days"


def status_emoji(conclusion: str | None) -> str:
    """Map a workflow conclusion to an emoji marker."""
    return {
        "success": "✅",
        "failure": "❌",
        "cancelled": "⏹️",
        "skipped": "⏭️",
        "timed_out": "⌛",
        None: "❓",
        "": "❓",
    }.get(conclusion, "❓")


# ── Build matrix ────────────────────────────────────────────────────────────


@dataclasses.dataclass
class Combo:
    variant: str
    flavor: str
    build_iso: bool
    build_qcow2: bool
    qcow2_screenshot: bool = False
    platforms: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.variant}-{self.flavor}"


def load_combos() -> list[Combo]:
    """Read build-config.yml and produce the screenshot matrix.

    We honor the same `build_iso` / `build_qcow2` flags the ISO builds use,
    plus the independent weekly QCOW2 screenshot matrix, so the report covers
    every cell that can produce screenshot evidence.
    """
    # The runner doesn't have yq pre-installed in every workflow. Use Python
    # for YAML parsing so this script has no external deps beyond `gh`.
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "PyYAML"], check=True)
        import yaml  # type: ignore[import-untyped]

    data = tunaos_config.matrix(tunaos_config.load())

    # `build_qcow2` controls release artifact publication, not the independent
    # weekly screenshot workflow. That workflow builds temporary QCOW2 disks
    # for more cells, so derive its coverage from its matrix rather than
    # silently hiding artifacts for cells whose release flag is false (#2801).
    screenshot_path = pathlib.Path(".github/workflows/weekly-qcow2-screenshots.yml")
    screenshot_data = yaml.safe_load(screenshot_path.read_text()) or {}
    screenshot_entries = (
        screenshot_data.get("jobs", {})
        .get("screenshot", {})
        .get("strategy", {})
        .get("matrix", {})
        .get("include", [])
    )
    qcow2_screenshot_combos = {
        (entry.get("variant"), entry.get("flavor"))
        for entry in screenshot_entries
        if entry.get("variant") and entry.get("flavor")
    }

    combos: list[Combo] = []
    for variant in data.get("variants", []):
        vid = variant["id"]
        for flavor in variant.get("flavors", []):
            fid = flavor["id"]
            qcow2_screenshot = (vid, fid) in qcow2_screenshot_combos
            if (
                not flavor.get("build_iso")
                and not flavor.get("build_qcow2")
                and not qcow2_screenshot
            ):
                # Skip image-only flavors that don't produce screenshots.
                continue
            # reusable-build-artifacts.yml names each ISO evidence
            # artifact with the safe platform. linux/amd64/v2 is a CPU
            # feature variant and gets no artifact job, so keep only the
            # real target architectures, amd64 first.
            declared = flavor.get("platforms") or variant.get("platforms") or []
            platforms = tuple(
                p for p in ISO_ARTIFACT_PLATFORMS if p in declared
            ) or ISO_ARTIFACT_PLATFORMS
            combos.append(
                Combo(
                    variant=vid,
                    flavor=fid,
                    build_iso=bool(flavor.get("build_iso")),
                    build_qcow2=bool(flavor.get("build_qcow2")),
                    qcow2_screenshot=qcow2_screenshot,
                    platforms=platforms,
                )
            )
    return combos


# ── Artifact lookup ─────────────────────────────────────────────────────────


def fetch_latest_artifact(
    name: str,
    dest_dir: pathlib.Path,
    filename: str = "screenshot.png",
) -> dict | None:
    """Download the most recent artifact with the given name.

    Returns dict with keys:
        path     — local path to the extracted `filename`
        created  — RFC3339 timestamp from the artifact
        run_id   — the workflow_run.id that produced it (for back-links)
    Or None if no matching artifact exists.

    The zip comes from the artifact API by id, not `gh run download`: the
    report already listed the artifact, so its id is exact, and a run can
    hold same-named artifacts from a matrix retry only as distinct ids.
    """
    data = gh_json(
        "api",
        f"/repos/{REPO}/actions/artifacts?name={name}&per_page=1",
    )
    artifacts = data.get("artifacts") or []
    if not artifacts:
        return None
    art = artifacts[0]
    if art.get("expired"):
        return None
    payload = gh(
        "api",
        f"/repos/{REPO}/actions/artifacts/{art['id']}/zip",
        text=False,
    )
    if payload.returncode != 0:
        return None
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload.stdout))
        # The artifact is flat for QCOW2 (`screenshot.png`) and for ISO
        # evidence (`00-boot.png`, `10-ready.png`, ...). Match the basename
        # so a caller may still use a nested staging directory.
        member = next(
            (n for n in archive.namelist() if pathlib.PurePosixPath(n).name == filename),
            None,
        )
        if member is None:
            return None
        dest = dest_dir / name
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / filename
        target.write_bytes(archive.read(member))
    except (zipfile.BadZipFile, KeyError, OSError):
        return None
    return {
        "path": target,
        "created": art.get("created_at"),
        "run_id": art["workflow_run"]["id"],
    }


def fetch_iso_screenshot(combo: Combo, dest_dir: pathlib.Path) -> dict | None:
    """Latest ISO boot screenshot from the current e2e artifact contract.

    reusable-build-artifacts.yml names the artifact
    `e2e-<variant>-<flavor>-<safeplatform>` and writes `10-ready.png` into
    it. The report used to ask for `<variant>-<flavor>-boot-screenshot`, a
    name the pipeline stopped producing in 5339b128a (2026-08-14), so every
    ISO cell rendered `_not available_` from the 2026-08-31 report on.

    Try each declared architecture, amd64 first. An artifact may be expired
    or missing for a cell whose ISO only builds on its weekly cadence; that
    is not a reason to hide a valid capture from the other architecture.
    """
    for platform in combo.platforms or ISO_ARTIFACT_PLATFORMS:
        safeplatform = platform.replace("/", "-")
        info = fetch_latest_artifact(
            f"e2e-{combo.key}-{safeplatform}",
            dest_dir,
            ISO_SCREENSHOT_FILE,
        )
        if info is not None:
            return info
    return None


# ── Workflow-status lookup ──────────────────────────────────────────────────


def latest_workflow_run(workflow_file: str) -> dict | None:
    """Most-recent completed run of the given workflow file."""
    runs = recent_workflow_runs(workflow_file, limit=1)
    return runs[0] if runs else None


def recent_workflow_runs(
    workflow_file: str,
    limit: int = 10,
    event: str | None = None,
) -> list[dict]:
    """Most-recent completed runs of the given workflow file.

    A scheduled build is often still running when the report is generated.
    Its `conclusion` is null until it finishes, which rendered as `❓` for
    every variant whose nightly started just before the report. The latest
    completed run is the last evidence that actually exists.

    More than one run matters because ISO/QCOW2 cells are cadence-gated:
    yellowfin's `weekly_day = 4` means its ISO jobs are skipped on the other
    nights, so the newest run can legitimately have no ISO evidence for a
    cell that an earlier run in this window tested. `event` narrows that
    window past the workflow_dispatch reruns that share the same branch.
    """
    try:
        query = (
            f"/repos/{REPO}/actions/workflows/{workflow_file}/runs"
            f"?per_page={limit}&branch=main&status=completed"
        )
        if event:
            query += f"&event={event}"
        data = gh_json("api", query)
        return data.get("workflow_runs") or []
    except Exception:
        return []


def build_status_for(variant: str) -> dict | None:
    """Latest Build <Variant> conclusion. Wraps the per-variant build
    workflows (build-yellowfin.yml etc.) so we don't have to special-case
    them at the call site."""
    return latest_workflow_run(f"build-{variant}.yml")


# Cached on the first call; iso-e2e.yml's run + jobs payload is the same
# for every combo so we only need one round-trip.
_E2E_JOBS_CACHE: dict[int, list[dict]] | None = None


def _job_matches_cell(job_name: str, variant: str, flavor: str) -> bool:
    """True when a job name names exactly this (variant, flavor) cell.

    Two shapes occur in a build run. The caller-side matrix row is
    `iso:<flavor> (linux-amd64)`; the reusable workflow's job is
    `... / ISO <variant>:<flavor>`. The boundary check matters: a plain
    prefix match on `yellowfin:gnome` would also accept
    `yellowfin:gnome-nvidia`.
    """
    for target in (f"iso:{flavor}", f"ISO {variant}:{flavor}"):
        if target not in job_name:
            continue
        tail = job_name.split(target, 1)[1]
        if not tail or tail[0] in " (:":
            return True
    return False


def _cell_result(jobs: list[dict], run: dict) -> dict | None:
    """One verdict for a cell from its executed jobs in a run, or None.

    A cell runs one job per architecture. A pass on one must not hide a
    failure on the other, so the first job that did not pass wins. A skipped
    or unfinished job proves nothing.
    """
    executed = [job for job in jobs if job.get("conclusion") not in (None, "skipped")]
    if not executed:
        return None
    job = next((j for j in executed if j["conclusion"] != "success"), executed[0])
    return {
        "conclusion": job["conclusion"],
        "html_url": job.get("html_url") or run.get("html_url"),
    }


def _run_jobs(run_id: int) -> list[dict]:
    """All jobs for a run, cached.

    A variant build runs one job per matrix cell and routinely exceeds one
    API page (Build Yellowfin 47099057314 has 202 jobs). Reading only page 1
    hides every ISO job sorted later, which is indistinguishable from "this
    cell never ran". Pages of 50 are used because the 100-job page for that
    run answers HTTP 502 under load; smaller pages are served reliably.

    A failed fetch is not cached: a transient 502 would otherwise make the
    rest of the report render `❓` for a run that did test the cell.
    """
    global _E2E_JOBS_CACHE
    if _E2E_JOBS_CACHE is None:
        _E2E_JOBS_CACHE = {}
    if run_id in _E2E_JOBS_CACHE:
        return _E2E_JOBS_CACHE[run_id]

    jobs: list[dict] = []
    page_size = 50
    try:
        page = 1
        while True:
            data = gh_json(
                "api",
                f"/repos/{REPO}/actions/runs/{run_id}/jobs"
                f"?per_page={page_size}&page={page}",
            )
            batch = data.get("jobs") or []
            jobs.extend(batch)
            total = data.get("total_count") or 0
            if len(batch) < page_size or len(jobs) >= total:
                break
            page += 1
    except Exception:
        return []
    _E2E_JOBS_CACHE[run_id] = jobs
    return jobs


# Per-variant recent build runs, so e2e_status_for does not re-list the same
# workflow once per flavor.
_BUILD_RUNS_CACHE: dict[str, list[dict]] = {}


def _candidate_build_runs(variant: str, extra: list[dict]) -> list[dict]:
    """Runs to search for a cell, newest first, deduplicated.

    `extra` holds the report's build status row and the run that produced the
    screenshot. The rest are cached recent completed runs, because cadence
    gating means the newest run may have skipped this cell's ISO job while an
    earlier run tested it. Run ids grow with time, so they give the order.
    """
    if variant not in _BUILD_RUNS_CACHE:
        _BUILD_RUNS_CACHE[variant] = recent_workflow_runs(
            f"build-{variant}.yml", limit=10, event="schedule"
        )
    runs = {run["id"]: run for run in [*extra, *_BUILD_RUNS_CACHE[variant]]}
    return [runs[run_id] for run_id in sorted(runs, reverse=True)]


def e2e_status_for(
    variant: str,
    flavor: str,
    build_run: dict | None = None,
    iso_run_id: int | None = None,
) -> dict | None:
    """Per-combo ISO boot conclusion.

    The evidence lives in the variant's own build run, where
    reusable-build-artifacts.yml runs one `iso:<variant>:<flavor>` job per
    architecture. The standalone `iso-e2e.yml` schedule only tests the fixed
    `albacore:gnome` cell, so consulting it alone rendered `❓` for 60 of the
    68 cells in the 2026-12-08 report even though the build runs had already
    boot-tested them.

    `iso_run_id` is the run that produced the cell's ISO screenshot artifact.
    It joins the search in date order and gets no priority: a newer run that
    failed before it uploaded a screenshot is the current state. Older runs
    matter because cadence gating means the newest run may have skipped this
    cell's ISO job. The workflow's top-level conclusion says nothing about a
    cell that was not in its matrix.
    """
    run = build_run if build_run is not None else build_status_for(variant)
    extra = [run] if run else []
    if iso_run_id is not None:
        extra.append({"id": iso_run_id, "html_url": f"https://github.com/{REPO}/actions/runs/{iso_run_id}"})

    for run in _candidate_build_runs(variant, extra):
        jobs = [j for j in _run_jobs(run["id"]) if _job_matches_cell(j.get("name", ""), variant, flavor)]
        if result := _cell_result(jobs, run):
            return result

    # Dedicated fallback: iso-e2e.yml's scheduled run. It only exercises the
    # fixed albacore:gnome cell, but for that cell it is independent evidence.
    run = latest_workflow_run("iso-e2e.yml")
    if not run:
        return None
    target_name = f"E2E {variant}:{flavor}"
    jobs = [
        job for job in _run_jobs(run["id"])
        if (tail := job.get("name", "").removeprefix(target_name)) != job.get("name", "")
        and (not tail or tail[0] in " (:")
    ]
    # A workflow-level success only proves the cells in its matrix.
    return _cell_result(jobs, run)


# ── Missing-package wishlist ────────────────────────────────────────────────


def extract_wishlist(variant: str, flavor: str, tmp_root: pathlib.Path) -> list[str]:
    """Pull /usr/share/tunaos/missing-on-<variant>.txt from the published
    image. We use `podman create + cp + rm` rather than `podman run` so we
    don't pay for `dnf` startup just to cat a file.

    Returns the deduped package-name list (without the header comments).
    """
    image = f"ghcr.io/{REPO_OWNER}/{variant}:{flavor}"
    container = subprocess.run(
        ["podman", "create", "--pull=newer", image],
        capture_output=True,
        text=True,
    )
    if container.returncode != 0:
        # Image probably doesn't exist or isn't reachable from the runner.
        return []
    cid = container.stdout.strip()
    try:
        host_path = tmp_root / f"missing-{variant}.txt"
        cp = subprocess.run(
            ["podman", "cp", f"{cid}:/usr/share/tunaos/missing-on-{variant}.txt", str(host_path)],
            capture_output=True,
        )
        if cp.returncode != 0 or not host_path.exists():
            return []
        names = sorted({
            line.strip()
            for line in host_path.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        })
        return names
    finally:
        subprocess.run(["podman", "rm", cid], capture_output=True)


# ── Screenshots branch I/O ──────────────────────────────────────────────────


def commit_screenshot(local_path: pathlib.Path, repo_path: str) -> bool:
    """Upload `local_path` to the `screenshots` branch at `repo_path`,
    overwriting any prior file at that location. Returns True on success."""
    if not local_path.is_file():
        return False
    existing = gh(
        "api",
        f"/repos/{REPO}/contents/{repo_path}?ref=screenshots",
        "--jq", ".sha",
    )
    existing_sha = existing.stdout.strip() if existing.returncode == 0 else ""
    payload = {
        "message": f"boot-report: {repo_path}",
        "content": base64.b64encode(local_path.read_bytes()).decode("ascii"),
        "branch": "screenshots",
    }
    if existing_sha and existing_sha != "null":
        payload["sha"] = existing_sha
    proc = subprocess.run(
        ["gh", "api", "--method", "PUT",
         f"/repos/{REPO}/contents/{repo_path}", "--input", "-"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def fetch_previous_hash(repo_path: str) -> str | None:
    """Get the sha256 of last week's screenshot for the same combo."""
    if not PREVIOUS_BRANCH_PATH:
        return None
    prev_path = repo_path.replace(TODAY_BRANCH_PATH, PREVIOUS_BRANCH_PATH, 1)
    api = gh(
        "api",
        f"/repos/{REPO}/contents/{prev_path}?ref=screenshots",
    )
    if api.returncode != 0:
        return None
    try:
        data = json.loads(api.stdout)
    except json.JSONDecodeError:
        return None
    raw = base64.b64decode(data.get("content", ""))
    if not raw:
        return None
    return hashlib.sha256(raw).hexdigest()


# ── Pruning ─────────────────────────────────────────────────────────────────


def prune_screenshots_branch(keep_weeks: int = 4) -> None:
    """Delete weekly directories in `screenshots/boot/` older than the last
    `keep_weeks` snapshots. Today's dir is always preserved."""
    api = gh(
        "api",
        f"/repos/{REPO}/contents/boot?ref=screenshots",
    )
    if api.returncode != 0:
        return
    try:
        entries = json.loads(api.stdout)
    except json.JSONDecodeError:
        return
    if not isinstance(entries, list):
        return
    dated_dirs = sorted(
        (e["name"] for e in entries if e.get("type") == "dir"),
        reverse=True,
    )
    to_delete = dated_dirs[keep_weeks:]
    for name in to_delete:
        # Walk the dir and delete each file (Contents API only deletes files).
        dir_api = gh("api", f"/repos/{REPO}/contents/boot/{name}?ref=screenshots")
        if dir_api.returncode != 0:
            continue
        for f in json.loads(dir_api.stdout):
            if f.get("type") != "file":
                continue
            subprocess.run(
                ["gh", "api", "--method", "DELETE",
                 f"/repos/{REPO}/contents/boot/{name}/{f['name']}",
                 "-f", f"message=boot-report: prune boot/{name}/{f['name']}",
                 "-f", "branch=screenshots",
                 "-f", f"sha={f['sha']}"],
                capture_output=True,
            )


# ── Report rendering ────────────────────────────────────────────────────────


def render_combo_row(
    combo: Combo,
    iso_info: dict | None,
    qcow2_info: dict | None,
    iso_changed: bool | None,
    qcow2_changed: bool | None,
    build_run: dict | None,
    e2e_run: dict | None,
) -> str:
    """Return the markdown stanza for one combo."""
    lines: list[str] = []
    lines.append(f"## `{combo.variant}` / `{combo.flavor}`")
    lines.append("")
    lines.append(f"**Image:** `ghcr.io/{REPO_OWNER}/{combo.variant}:{combo.flavor}`")

    # Status line: build conclusion + e2e conclusion at a glance
    build_emoji = status_emoji(build_run.get("conclusion") if build_run else None)
    build_url = build_run.get("html_url") if build_run else ""
    e2e_emoji = status_emoji(e2e_run.get("conclusion") if e2e_run else None)
    e2e_url = e2e_run.get("html_url") if e2e_run else ""
    status_pieces = [
        f"build {build_emoji}" + (f" ([run]({build_url}))" if build_url else ""),
        f"e2e {e2e_emoji}" + (f" ([run]({e2e_url}))" if e2e_url else ""),
    ]
    lines.append("**Status:** " + " · ".join(status_pieces))
    lines.append("")

    # Per-screenshot row
    def cell(info: dict | None, changed: bool | None, kind: str) -> str:
        if info is None:
            return "_not available_"
        emoji, age = age_marker(info.get("created"))
        change_tag = ""
        if changed is True:
            change_tag = " · ✨ changed"
        elif changed is False:
            change_tag = " · = same"
        return (
            f"{emoji} {age}{change_tag}"
            f"<br>[![{combo.key} {kind}]({info['url']})]({info['url']})"
            f"<br><sub>[run](https://github.com/{REPO}/actions/runs/{info['run_id']})</sub>"
        )

    if iso_info or qcow2_info:
        lines.append("| ISO Boot | QCOW2 Boot |")
        lines.append("|:---:|:---:|")
        lines.append(
            "| "
            + cell(iso_info, iso_changed, "iso")
            + " | "
            + cell(qcow2_info, qcow2_changed, "qcow2")
            + " |"
        )
    else:
        lines.append("_no screenshots available for this combo_")
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def render_report(
    combos_data: list[dict],
    wishlist: dict[str, list[str]],
) -> str:
    """Final markdown for the issue body."""
    out: list[str] = []
    out.append(f"# 🖥️ Weekly Boot Screenshot Report")
    out.append("")
    out.append(f"**Generated:** {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    out.append("")
    out.append("Each combo shows the ISO and QCOW2 boot screenshots from the latest")
    out.append("artifacts, the conclusion of the most recent Build and ISO E2E runs,")
    out.append("and whether the screenshot changed vs. last week's snapshot.")
    out.append("")
    out.append("Legend: ✅ fresh (≤7d) · ⚠️ stale (8–30d) · ❌ very stale (>30d)")
    out.append("· ✨ changed vs last week · = unchanged")
    out.append("")
    out.append("---")
    out.append("")

    # Split combos into fresh and stale so the alarming ones aren't buried
    fresh: list[str] = []
    stale: list[str] = []
    for row in combos_data:
        rendered = row["rendered"]
        if row["stale"]:
            stale.append(rendered)
        else:
            fresh.append(rendered)

    if fresh:
        out.append("## Fresh screenshots")
        out.append("")
        out.extend(fresh)
    if stale:
        out.append("## ⚠️ Stale or missing screenshots")
        out.append("")
        out.append(
            "These combos have screenshots older than 7 days (or none at all). "
            "Check if the underlying build is still healthy before publishing."
        )
        out.append("")
        out.extend(stale)

    # Aggregate the EL10 wishlist
    if wishlist:
        out.append("## 📦 EL10 packaging wishlist")
        out.append("")
        out.append(
            "Packages requested by build_scripts but not in the active EL10 "
            "repos (BaseOS/AppStream/EPEL/CRB/COPRs). Candidates for "
            "[tuna-os/tunaos-packages](https://github.com/tuna-os/tunaos-packages)."
        )
        out.append("")
        # Flatten + dedupe across all images
        all_missing: dict[str, set[str]] = {}
        for variant, names in wishlist.items():
            for n in names:
                all_missing.setdefault(n, set()).add(variant)
        if all_missing:
            out.append("| Package | Missing on |")
            out.append("|---|---|")
            for pkg in sorted(all_missing):
                variants = ", ".join(sorted(all_missing[pkg]))
                out.append(f"| `{pkg}` | {variants} |")
            out.append("")

    # Delivery footer: no prebuilt ISO is uploaded anywhere. Users build or
    # write media from the GHCR images.
    out.append("## 🚀 ISOs")
    out.append("")
    out.append("ISOs are not uploaded. Users build them from the GHCR images in the browser builder or write them with Escape Hatch.")

    return "\n".join(out)


# ── Main ────────────────────────────────────────────────────────────────────


def main() -> int:
    combos = load_combos()
    print(f"==> Loaded {len(combos)} combos from build-config.yml", file=sys.stderr)

    work_root = pathlib.Path(tempfile.mkdtemp(prefix="boot-report-"))

    # Pre-fetch the per-variant build status (one workflow per variant);
    # e2e is per-combo now so it's fetched inline below (cached internally).
    build_runs: dict[str, dict | None] = {}

    combos_data: list[dict] = []
    wishlist: dict[str, list[str]] = {}

    for combo in combos:
        print(f"==> {combo.key}", file=sys.stderr)
        if combo.variant not in build_runs:
            build_runs[combo.variant] = build_status_for(combo.variant)
        iso_info = None
        if combo.build_iso:
            iso_info = fetch_iso_screenshot(combo, work_root)
        e2e_run = e2e_status_for(
            combo.variant,
            combo.flavor,
            build_runs[combo.variant],
            iso_info["run_id"] if iso_info else None,
        )
        qcow2_info = None
        if combo.build_qcow2 or combo.qcow2_screenshot:
            qcow2_info = fetch_latest_artifact(
                f"{combo.key}-qcow2-boot-screenshot", work_root
            )

        # Upload to the screenshots branch + record the public URL on the
        # info dict so render_combo_row can embed it.
        iso_changed = qcow2_changed = None
        if iso_info:
            repo_path = f"{TODAY_BRANCH_PATH}/{combo.key}-iso.png"
            commit_screenshot(iso_info["path"], repo_path)
            iso_info["url"] = (
                f"https://raw.githubusercontent.com/{REPO}/screenshots/{repo_path}"
            )
            new_hash = hashlib.sha256(iso_info["path"].read_bytes()).hexdigest()
            prev_hash = fetch_previous_hash(repo_path)
            if prev_hash is not None:
                iso_changed = new_hash != prev_hash
        if qcow2_info:
            repo_path = f"{TODAY_BRANCH_PATH}/{combo.key}-qcow2.png"
            commit_screenshot(qcow2_info["path"], repo_path)
            qcow2_info["url"] = (
                f"https://raw.githubusercontent.com/{REPO}/screenshots/{repo_path}"
            )
            new_hash = hashlib.sha256(qcow2_info["path"].read_bytes()).hexdigest()
            prev_hash = fetch_previous_hash(repo_path)
            if prev_hash is not None:
                qcow2_changed = new_hash != prev_hash

        # Wishlist is per-variant (lib.sh writes one file per variant), so
        # only fetch on the first flavor we encounter for that variant.
        if combo.variant not in wishlist:
            wishlist[combo.variant] = extract_wishlist(combo.variant, combo.flavor, work_root)

        # Determine staleness for sorting
        worst_age_days = -1
        for info in (iso_info, qcow2_info):
            if info and info.get("created"):
                try:
                    ts = dt.datetime.fromisoformat(info["created"].replace("Z", "+00:00"))
                    days = (dt.datetime.now(dt.timezone.utc) - ts).days
                    worst_age_days = max(worst_age_days, days)
                except ValueError:
                    pass
        is_stale = worst_age_days > FRESH_DAYS or (iso_info is None and qcow2_info is None)

        combos_data.append({
            "rendered": render_combo_row(
                combo,
                iso_info,
                qcow2_info,
                iso_changed,
                qcow2_changed,
                build_runs[combo.variant],
                e2e_run,
            ),
            "stale": is_stale,
        })

    # Drop empty wishlists so the final table doesn't show them
    wishlist = {k: v for k, v in wishlist.items() if v}

    report = render_report(combos_data, wishlist)
    print(report)

    # Best-effort prune; never fatal
    try:
        prune_screenshots_branch()
    except Exception as e:
        print(f"prune skipped: {e}", file=sys.stderr)

    shutil.rmtree(work_root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
