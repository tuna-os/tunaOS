#!/usr/bin/env python3
"""Regenerate the data tables in docs/MATRIX-STATUS.md.

Only the block between the GENERATED markers is rewritten. Everything else —
the scope section, the systemic gaps, the failure modes — is hand-written
narrative that no generator should be touching.

The whole point of the document is that "never tested" is distinguishable from
"passing", so this script is deliberately conservative: a cell is only marked
pass or fail if a named run actually asserted it. Anything else is UNTESTED,
and an API failure raises rather than silently degrading a cell to unknown —
a status page that quietly downgrades itself is worse than no status page.

Usage:
    scripts/gen-matrix-status.py [--check | --check-structure]

    --check            exit 1 if the file would change (for CI drift detection)
    --check-structure  exit 1 only if the block differs in ways a pull request
                       controls — hand-edits and build-config drift — ignoring
                       content that is a function of live CI state. Collects
                       no live evidence at all: no API calls, runs in seconds
"""

from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import tunaos_config

import argparse
import datetime
import difflib
import functools
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request
from collections import defaultdict

# The scoring rules live in a pure module beside this script (tunaOS#2532).
# Tests load this file by path, so its directory is not always on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.gh import gh_json as _gh_json  # noqa: E402
from lib.gh import run as _gh_run  # noqa: E402
from lib.publish_destination import registry_and_namespace  # noqa: E402
import image_installer_results  # noqa: E402
import receipt_freshness  # noqa: E402
import matrix_evaluator  # noqa: E402
from matrix_snapshot import (  # noqa: E402
    CONFIGURATION_FILES, configuration_digest, historical_notice, load_retained_inputs, snapshot_identity,
)

# Re-exported for backwards-compatibility with callers (tunaOS#2532).
composite_verdict = matrix_evaluator.composite_verdict
criterion_scope_allows = matrix_evaluator.criterion_scope_allows
green_axes_without_evidence = matrix_evaluator.green_axes_without_evidence
is_stale = matrix_evaluator.is_stale

# The repository whose Actions history is read: the one running this (Actions
# sets GITHUB_REPOSITORY); the stock repository outside Actions.
REPO = os.environ.get("GITHUB_REPOSITORY") or "tuna-os/tunaOS"
DOC = Path("docs/MATRIX-STATUS.md")
PROV = Path("docs/matrix-provenance.json")
CONFIG = Path(".github/build-config.yml")
GREEN_CRITERIA = Path(".github/green-criteria.yml")
# The git checkout this script lives in; built_flavors_at() reads past
# configurations from its history.
CHECKOUT = Path(__file__).resolve().parents[1]
FULL_SWEEP_DATES: dict[str, str] = {}
# (run_id, job name) -> {arch: digest} the job recorded with its
# `tested-digest:` marker step. Filled by _collect_latest_results().
JOB_DIGESTS: dict[tuple[str, str], dict[str, str]] = {}

# Digest evidence convention (tunaOS#3381 exit item 4). One value format,
# "<arch>=sha256:<64 hex>" tokens separated by spaces, in two carriers:
#
#   a step named "tested-digest: <spec>" (or "promoted-digest: <spec>" in
#     Promote) in jobs whose conclusion is the verdict: the Gate, LUKS,
#     installer smoke and bootc lifecycle. The collector already reads every
#     such job, and the jobs API returns step names with it, so this costs no
#     API call and adds no failure mode. A marker step that did not succeed
#     is ignored.
#   a "tested_digest" field in each cell row of the artifacts whose content
#     is the verdict (desktop-contract-baseline all.json, package-parity-
#     baseline parity.json), which the collector already downloads.
# The architecture may carry a variant: Podman writes "amd64/v2".
_DIGEST_TOKEN = re.compile(r"([a-z0-9_/]+)=(sha256:[0-9a-f]{64})")


def parse_digest_spec(text) -> dict[str, str] | None:
    """{arch: digest} from a digest spec, or None when absent or malformed."""
    if not isinstance(text, str):
        return None
    out: dict[str, str] = {}
    for token in text.split():
        match = _DIGEST_TOKEN.fullmatch(token)
        if not match or match[1] in out:
            return None
        out[match[1]] = match[2]
    return out or None


def step_digest(job: dict, marker: str) -> dict[str, str] | None:
    """The digest a job's successful `<marker>: <spec>` step records."""
    prefix = f"{marker}: "
    for step in job.get("steps") or []:
        name = step.get("name") or ""
        if step.get("conclusion") == "success" and name.startswith(prefix):
            return parse_digest_spec(name[len(prefix):])
    return None


# Runtime branding record: the Gate job's step NAMED
# `branding: status=<ok|fail|absent> failed=<id[,id...]|->`, written from
# corral-boot-gate.sh's branding-verdict.txt (same carrier as tested-digest:
# the jobs API already returns step names, so no extra call). Check ids are
# the image checker's stable ids (`hostname`, `boot.efi`,
# `desktop.gnome.user`, ...). ok and absent carry no failed ids; fail
# normally names them, and `failed=-` on fail still scores fail, so a lost id
# list cannot hide a failure. A step that did not succeed, or whose name does
# not parse, records nothing: the cell then scores absent, never pass.
_BRANDING_STEP = re.compile(
    r"branding: status=(?P<status>ok|fail|absent) "
    r"failed=(?P<failed>-|[a-z0-9][a-z0-9._-]*(?:,[a-z0-9][a-z0-9._-]*)*)"
)


def parse_branding_step(name) -> dict | None:
    """{"status", "failed"} from a branding step name, or None if malformed."""
    match = _BRANDING_STEP.fullmatch(name) if isinstance(name, str) else None
    if not match:
        return None
    failed = [] if match["failed"] == "-" else match["failed"].split(",")
    if failed and match["status"] != "fail":
        return None  # ok/absent with failed ids contradicts itself
    return {"status": match["status"], "failed": failed}


def step_branding(job: dict) -> dict | None:
    """The branding verdict a job's successful `branding:` step records."""
    for step in job.get("steps") or []:
        if step.get("conclusion") != "success":
            continue
        record = parse_branding_step(step.get("name"))
        if record:
            return record
    return None


# The build's own Desktop contract job (reusable-build-image.yml
# verify_desktop) runs the sweep's desktop and wishlist checks, and the parity
# audit's measure, on the -candidate that Promote then publishes. Its step
# conclusions are the verdicts, its `tested-digest:` step names the image, and
# its `parity: <ok|broken|suspect> delta=<n>` step records parity.
_CONTRACT_STEPS = {
    "desktop": "Verify desktop experience",
    "no_silent_omissions": "Verify package wishlist",
}
_PARITY_STEP = re.compile(r"parity: (?P<verdict>ok|broken|suspect) delta=-?[0-9]+")


def step_contract(job: dict) -> dict | None:
    """{"digest", axis: "success"|"failure", ...} from a Desktop contract job.

    None without a tested digest: unbound evidence never replaces a sweep
    result. An axis whose step did not reach a verdict is left out.
    """
    digest = step_digest(job, "tested-digest")
    if not digest:
        return None
    record: dict = {"digest": digest}
    steps = job.get("steps") or []
    for axis, name in _CONTRACT_STEPS.items():
        for step in steps:
            if step.get("name") == name and step.get("conclusion") in ("success", "failure"):
                record[axis] = step["conclusion"]
    for step in steps:
        match = _PARITY_STEP.fullmatch(step.get("name") or "")
        if match and step.get("conclusion") == "success":
            record["parity"] = "success" if match["verdict"] == "ok" else "failure"
    return record


def artifact_digests(cells: list[dict]) -> dict[str, dict[str, str]]:
    """cell -> {arch: digest} from baseline rows that carry tested_digest."""
    out: dict[str, dict[str, str]] = {}
    for row in cells:
        spec = parse_digest_spec(row.get("tested_digest"))
        if spec and row.get("cell"):
            out[row["cell"]] = spec
    return out


BEGIN = "<!-- BEGIN GENERATED — scripts/gen-matrix-status.py -->"
END = "<!-- END GENERATED -->"

# How many recent COMPLETED runs to walk per workflow.
#
# This was 20, with the reasoning "newest wins per cell, so this only needs to
# be deep enough to reach the last full sweep". That holds while cells are
# tested in sweeps. It breaks the moment they are dispatched one at a time:
# ~15 single-cell luks-e2e runs in one morning pushed every earlier result out
# of the window, and the generator reported
#
#   -**3 of 54** cells green (41 tested, 13 never tested).
#   +**7 of 53** cells green (10 tested, 43 never tested).
#
# flipping whole rows — every marlin cell, most of yellowfin and albacore —
# from a real ❌ or ✅ to ⬜ "never tested". Those results had not been
# superseded; they had scrolled off. This file's own header argues that a
# status page which quietly downgrades itself is worse than no status page,
# and that is exactly what happened.
#
# Depth is cheap in correctness and linear in API calls (one `run view` each),
# so it is set to cover a heavy debugging day rather than a sweep. Counting only
# completed runs (see FETCH_DEPTH below) matters as much, for the same reason.
#
# 80 was measured against live data and lands ON the cliff edge rather than past
# it: walking it, cells were still being discovered at positions 74, 75, 76, 78,
# 79 and 80 — the window ends part-way through the last sweep, not after it. Two
# walks minutes apart disagreed about `yellowfin:xfce`, ❌ in one and ⬜ "never
# tested" in the other, because a run completing at the head pushed its result
# past the boundary. A depth that reports a different table depending on the
# minute it runs is the same silent downgrade, just intermittent, and it also
# drifts the generated prose (the stale-NVIDIA count) with it.
#
# Measured tallies for the same repo, minutes apart, varying only this number:
#
#    20 →  8 of 53 green (11 tested, 42 never tested)
#    80 → 24 of 53 green (41 tested, 12 never tested)
#   150 → 24 of 53 green (41 tested, 12 never tested)
#   200 → 29 of 54 green (50 tested,  4 never tested)
#
# The plateau between 80 and 150 is why 80 looked sufficient: the next sweep
# worth reaching sits past 150, so a spot check at any depth in between agrees
# with itself and still misses two thirds of the untested cells. 200 reaches it
# — the oldest still-authoritative result moves from 2026-08-05 back to
# 2026-08-01 — and whole rows (bonito-rawhide, flounder-sid) come back with it.
#
# Do not read 200 as the saturation point; read it as the depth at which the
# walk stopped telling us it was truncating. latest_results warns on stderr
# when the oldest run it examined was still producing first-time results, which
# is the condition that made 20 and then 80 wrong, and it is silent at 200 (see issue #931).
# Raise this when that warning appears rather than when a row looks wrong.
RUN_DEPTH = 200

# Queued and in-progress runs carry no results, so they must not consume window
# slots: during a dispatch sweep half the newest runs are in flight, and letting
# them eat the window silently demoted cells a completed run had already
# asserted back to "never tested" — the exact absence-of-evidence failure this
# document exists to prevent. So fetch wider and count only completed runs.
FETCH_DEPTH = RUN_DEPTH * 4

DESKTOPS = ["gnome", "kde", "cosmic", "niri", "xfce"]

PASS, FAIL, UNTESTED, NA = "✅", "❌", "⬜", "—"


def gh_json(*args: str):
    """Thin adapter over the shared lib.gh.gh_json(), keeping this module's
    original varargs call signature (`gh_json("run", "view", ...)`).

    Tests patch this module attribute, and every caller below resolves it
    via module globals, so that keeps working (tunaOS#2716).
    """
    return _gh_json(list(args))


def gh_json_required(*args: str):
    """gh_json for queries whose failure must not read as "no runs".

    gh_json returns None both for "gh failed three times" and for empty
    output, and callers that write `gh_json(...) or []` turn the first into
    "this workflow has never run". On 2026-09-24 that is what happened to
    build-bonito.yml: the refresh (run 35990117734) scored all 16 bonito cells
    untested with no run named, although every one of them had promoted in
    run 35881676275 the day before, and 16/16 still re-derive from that run
    today. The module docstring promises that an API failure raises rather
    than degrading a cell to unknown; this is the call that keeps it.
    """
    out = gh_json(*args)
    if out is None:
        raise RuntimeError(
            f"gh {' '.join(args)} returned nothing after 3 attempts; refusing "
            "to score the cells it covers as untested"
        )
    return out

# `gh run view --json jobs` always asks for 100 jobs per page, and for some
# large runs the jobs endpoint answers that page size with HTTP 502 every
# time: 31224494825 (LUKS E2E, 113 jobs), 38713238238 (Bootc Lifecycle, 153)
# and 38592759334 (Build Bonito, 138) on 2026-10-16, while per_page=50 on
# the same runs answered in seconds. The 502 on 38592759334 failed the
# regenerate check on every pull request, because the build walk raised on it.
JOBS_PAGE = 50


def run_jobs(run_id: str) -> list[dict] | None:
    """A run's jobs (latest attempt), or None when no query could read them.

    `gh run view` first; when it keeps failing, the jobs endpoint again in
    smaller pages. None means the run is unreadable, not that it has no jobs:
    callers decide whether that is skippable.
    """
    detail = gh_json("run", "view", run_id, "--repo", REPO, "--json", "jobs")
    if detail is not None:
        return detail.get("jobs") or []
    pages = gh_json(
        "api", "--paginate", "--slurp",
        f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page={JOBS_PAGE}",
    )
    if pages is None:
        return None
    return [job for page in pages for job in page.get("jobs") or []]


class WorkflowNotOnMain(Exception):
    """The workflow file has never existed on main, so it has no runs there."""


def workflow_not_on_main(workflow: str) -> bool:
    """True only when GitHub answers 404 for the workflow itself.

    A pull request that adds a variant also adds its build workflow, which
    GitHub does not know until it reaches main: both the workflow and its runs
    answer HTTP 404. That is a real "no runs", unlike a failed query. Any other
    failure returns False, so the caller still raises (gh_json_required).
    """
    proc = _gh_run(["api", f"repos/{REPO}/actions/workflows/{workflow}"])
    return proc.returncode != 0 and "HTTP 404" in (proc.stderr or "")


def _newest_main_run(workflow: str) -> str | None:
    """Id of the workflow's newest run on main, from a query of its own.

    Raises WorkflowNotOnMain when the workflow does not exist on main, and
    RuntimeError when the query failed for any other reason.
    """
    args = ("api", f"repos/{REPO}/actions/workflows/{workflow}/runs?branch=main&per_page=1")
    out = gh_json(*args)
    if out is None and workflow_not_on_main(workflow):
        raise WorkflowNotOnMain(workflow)
    if out is None:
        out = gh_json_required(*args)
    runs = (out or {}).get("workflow_runs") or []
    return str(runs[0]["id"]) if runs else None


# How far back build_stage_results() reads a variant's build runs. Ten runs
# was a nightly variant's ten nights, but a weekly flavor (hwe, nvidia,
# cachyos: variants.<v>.weekly_flavors) is built by one run a week, and
# Promote of a nightly dispatches the hardware overlays, so bonito logs about
# four runs a day. On 2026-12-06 bonito's Tuesday build (run 46746003010,
# base-nvidia and base-hwe promoted) was the 15th run back, and nine bonito
# weekly cells read "builds: untested" for a week they had built. The walk
# stops as soon as every cell has a verdict, so a wider list costs only the
# cells no newer run built; runs older than the weekly window are not read at
# all, since the freshness SLA would score their evidence stale anyway.
BUILD_RUN_LIMIT = 60
BUILD_WINDOW_DAYS = matrix_evaluator.WEEKLY_SLA_DAYS + 1


def _parse_run_time(created_at: str | None) -> datetime.datetime | None:
    if not created_at:
        return None
    try:
        started = datetime.datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=datetime.timezone.utc)
    return started


def within_build_window(runs: list[dict]) -> list[dict]:
    """The runs started at most BUILD_WINDOW_DAYS before the newest one.

    Measured from the newest run, not the clock, so a refresh reads the same
    runs whenever it happens to fire. An undated run is kept: the walk, not
    this filter, decides what it holds.
    """
    times = [t for t in (_parse_run_time(r.get("createdAt")) for r in runs) if t]
    if not times:
        return list(runs)
    floor = max(times) - datetime.timedelta(days=BUILD_WINDOW_DAYS)
    return [
        r for r in runs
        if (t := _parse_run_time(r.get("createdAt"))) is None or t >= floor
    ]


def main_runs(workflow: str, limit: int = 10) -> list[dict]:
    """The workflow's newest runs on main, checked to actually start at the newest.

    The Matrix Status refreshes of 2026-09-25 08:10 and 08:45 each scored one
    variant from a run about ten runs back: skipjack from 35351369196
    (2026-09-18), then albacore from 35429236550 (2026-09-19). Neither
    variant had changed; the other refresh read both from 2026-09-24 runs.
    The nine newer runs contributed nothing, the old run fell outside the
    freshness SLA, and 16 cells a refresh went from green to untested with no
    warning in the log. A list that does not contain the workflow's newest run
    is not the newest runs, so it is re-fetched, and the refresh fails rather
    than publish cells scored from a stale page.
    """
    try:
        newest = _newest_main_run(workflow)
    except WorkflowNotOnMain:
        # New in this pull request: no run on main can score its cells, so
        # they stay untested, as for a workflow that exists with zero runs.
        print(f"note: {workflow} is not on main yet; its cells have no runs", file=sys.stderr)
        return []
    for attempt in range(3):
        runs = gh_json_required(
            "run", "list", "--repo", REPO,
            "--workflow", workflow,
            "--branch", "main", "--limit", str(limit),
            "--json", "databaseId,conclusion,createdAt,headSha",
        )
        if newest is None or any(str(r["databaseId"]) == newest for r in runs):
            return runs
        print(
            f"warning: gh run list {workflow} did not contain its newest run "
            f"{newest} (attempt {attempt + 1}/3); fetching again",
            file=sys.stderr,
        )
        time.sleep(5)
        # A run can start between the two queries; take the newest again.
        newest = _newest_main_run(workflow)
    raise RuntimeError(
        f"gh run list {workflow} never contained the newest run on main "
        f"({newest}); refusing to score its cells from an older page"
    )

def load_build_config(config_path: Path = CONFIG) -> dict:
    """Load .github/build-config.yml using PyYAML or internal fallback parser."""
    if config_path == CONFIG:
        return tunaos_config.matrix(tunaos_config.load())
    try:
        import yaml
        return yaml.safe_load(config_path.read_text())
    except ImportError:
        pass
    content = config_path.read_text()
    def parse_platforms(text: str, default: list[str]) -> list[str]:
        inline = re.search(r"(?m)^[ \t]*platforms:\s*\[(.*?)\]", text)
        if inline:
            return [
                value.strip().strip("\"'")
                for value in inline.group(1).split(",")
                if value.strip()
            ]
        block = re.search(
            r"(?m)^[ \t]*platforms:\s*\n"
            r"(?P<items>(?:[ \t]*-\s*[^#\n]+\n?)+)",
            text,
        )
        if block:
            values = []
            for item in block.group("items").splitlines():
                value = item.strip()[1:].split("#", 1)[0].strip().strip("\"'")
                if value:
                    values.append(value)
            if values:
                return values
        return list(default)

    iso_groups = []
    if "iso_groups:" in content:
        ig_section = content.split("iso_groups:\n", 1)[1].split("\n\n", 1)[0]
        current_g = None
        for line in ig_section.splitlines():
            line = line.strip()
            if line.startswith("- suffix:"):
                if current_g:
                    iso_groups.append(current_g)
                suf = line.split(":", 1)[1].strip().strip("\"'")
                current_g = {"suffix": suf, "publish": True, "flavors": [], "offline_flavors": []}
            elif line.startswith("publish:") and current_g:
                current_g["publish"] = line.split(":", 1)[1].strip() == "true"
            elif line.startswith("flavors:") and current_g:
                flavs = line.split("[", 1)[1].split("]", 1)[0].split(",")
                current_g["flavors"] = [fl.strip() for fl in flavs if fl.strip()]
            elif line.startswith("offline_flavors:") and current_g:
                flavs = line.split("[", 1)[1].split("]", 1)[0].split(",")
                current_g["offline_flavors"] = [fl.strip() for fl in flavs if fl.strip()]
        if current_g:
            iso_groups.append(current_g)

    variants = []
    v_section = content.split("variants:\n", 1)[1]
    raw_vars = re.split(r"\n  - id: ", "\n" + v_section)
    for rv in raw_vars:
        if not rv.strip():
            continue
        lines = rv.strip().splitlines()
        vid = lines[0].split("#")[0].strip().strip("\"'")
        v_platforms = parse_platforms(
            rv.split("flavors:\n", 1)[0],
            ["linux/amd64", "linux/arm64"],
        )
        flavors = []
        if "flavors:" in rv:
            fl_text = rv.split("flavors:\n", 1)[1]
            raw_fls = re.split(r"\n      - id: ", "\n" + fl_text)
            for rf in raw_fls:
                if not rf.strip():
                    continue
                fl_lines = rf.strip().splitlines()
                fid = fl_lines[0].split("#")[0].strip().strip("\"'")
                b_img = "build_image: true" in rf
                b_iso = "build_iso: true" in rf
                b_qcow2 = "build_qcow2: true" in rf
                f_platforms = parse_platforms(rf, v_platforms)
                flavors.append({
                    "id": fid,
                    "build_image": b_img,
                    "build_iso": b_iso,
                    "build_qcow2": b_qcow2,
                    "luks_e2e": "luks_e2e: false" not in rf,
                    "platforms": f_platforms,
                })
        variants.append({
            "id": vid,
            "platforms": v_platforms,
            "flavors": flavors,
        })
    return {"iso_groups": iso_groups, "variants": variants}


def _matrix(key: str, desktops_only: bool) -> dict[str, set[str]]:
    """variant -> {flavors where <key> is true}, from build-config.yml."""
    cfg = load_build_config(CONFIG)
    out: dict[str, set[str]] = {}
    for variant in cfg.get("variants", []):
        flavors = {
            f["id"]
            for f in variant.get("flavors", [])
            if f.get(key) and (not desktops_only or f["id"] in DESKTOPS)
        }
        if flavors:
            out[variant["id"]] = flavors
    return out


def built_flavors_at(sha: str | None, variant: str) -> set[str] | None:
    """{flavors where build_image is true} for <variant> in tunaos.toml at
    commit <sha>, or None when that cannot be known.

    Read from the local checkout with `git show`, never from the API: this
    answers whether an unreadable run could hold a cell's verdict, and a query
    that can 502 must not decide that. A variant absent at <sha> builds
    nothing (empty set). Anything not answerable from the checkout — no SHA,
    a commit the clone lacks, a commit before tunaos.toml existed, a shape
    that is not the variants table — is None, and callers must treat None as
    "may have built it".
    """
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return None
    proc = subprocess.run(
        ["git", "-C", str(CHECKOUT), "show", f"{sha}:tunaos.toml"],
        capture_output=True,
    )
    if proc.returncode != 0:
        return None
    try:
        variants = tunaos_config.parse(proc.stdout, f"{sha}:tunaos.toml")["variants"]
        flavors = variants[variant]["flavors"] if variant in variants else []
        return {f["id"] for f in flavors if f.get("build_image") is True}
    except (tunaos_config.ConfigError, KeyError, TypeError, AttributeError):
        return None


def iso_matrix() -> dict[str, set[str]]:
    """Cells that ship an ISO. The denominator for installer smoke."""
    return _matrix("build_iso", desktops_only=False)


def luks_matrix() -> dict[str, set[str]]:
    """Cells the default LUKS matrix actually schedules."""
    cfg = load_build_config(CONFIG)
    out: dict[str, set[str]] = {}
    for variant in cfg.get("variants", []):
        for flavor in variant.get("flavors", []):
            flavor_id = flavor["id"]
            if (
                not flavor.get("build_image")
                or flavor.get("luks_e2e", True) is False
                or flavor_id == "base"
                or flavor_id.startswith("base-")
            ):
                continue
            platforms = flavor.get("platforms")
            if platforms is None:
                platforms = variant.get("platforms") or []
            if "linux/amd64" not in platforms:
                continue
            out.setdefault(variant["id"], set()).add(flavor_id)
    return out


def _is_beta_lifecycle_cell(cell: str) -> bool:
    variant_id, flavor_id = cell.split(":", 1)
    return (
        "rawhide" in variant_id
        or "sid" in variant_id
        or variant_id == "guppy"
        or "asahi" in flavor_id
        or "zfs" in flavor_id
    )


def lifecycle_validation_jobs(config: dict | None = None) -> set[str]:
    """Exact validating job names, including cells formerly in the stable lane."""
    config = config or load_build_config(CONFIG)
    jobs = set()
    for variant in config.get("variants", []):
        variant_id = variant["id"]
        for flavor in variant.get("flavors", []):
            flavor_id = flavor["id"]
            if (not flavor.get("build_image") or flavor_id == "base"
                    or flavor_id.startswith("base-")):
                continue
            platforms = flavor.get("platforms")
            if platforms is None:
                platforms = variant.get("platforms") or []
            cell = f"{variant_id}:{flavor_id}"
            for architecture in ("amd64", "arm64"):
                if f"linux/{architecture}" in platforms:
                    jobs.add(f"{cell} ({architecture})")
    return jobs


def lifecycle_sweep_jobs(config: dict | None = None) -> set[str]:
    """Exact validating job names in an unfiltered stable lifecycle matrix."""
    return {
        job for job in lifecycle_validation_jobs(config)
        if not _is_beta_lifecycle_cell(job.rsplit(" (", 1)[0])
    }


def _collect_latest_results(
    workflow: str,
    name_re: str,
    full_sweep_cells: set[str] | None = None,
    cell_name=None,
) -> tuple[dict[str, tuple[str, str, str]], str]:
    """Newest per-job results and newest run that covered the full cell set."""
    runs = gh_json(
        "run", "list", "--repo", REPO, "--workflow", workflow,
        "--branch", "main", "--limit", str(FETCH_DEPTH),
        "--json", "databaseId,createdAt,status",
    ) or []
    pattern = re.compile(name_re)
    found: dict[str, tuple[str, str, str]] = {}
    full_sweep_date = ""
    found_cells: set[str] = set()
    walked = 0
    deepest_was_new = False
    for run in runs:
        if run.get("status") != "completed":
            continue
        if walked >= RUN_DEPTH:
            break
        walked += 1
        run_id, date = str(run["databaseId"]), run["createdAt"][:10]
        jobs = run_jobs(run_id) or []
        run_cells: set[str] = set()
        deepest_was_new = False
        for job in jobs:
            name, conclusion = job.get("name", ""), job.get("conclusion")
            if not pattern.search(name) or conclusion not in ("success", "failure"):
                continue
            normalized = cell_name(name) if cell_name is not None else name
            if not normalized:
                continue
            if name not in found:
                deepest_was_new = True
                digest = step_digest(job, "tested-digest")
                if digest:
                    JOB_DIGESTS[(run_id, name)] = digest
            found.setdefault(name, (conclusion, date, run_id))
            run_cells.add(normalized)
            found_cells.add(normalized)
        if (
            not full_sweep_date
            and full_sweep_cells
            and full_sweep_cells <= run_cells
        ):
            full_sweep_date = date

        # Keep walking the bounded history after finding a full sweep. Targeted
        # reruns can make the newest per-cell answers span older runs, including
        # rawhide and sid cells that were not in the latest sweep. The sweep
        # date records the newest complete assertion; it is not a reason to
        # discard older authoritative cell results.
    # Say so when the window is the thing deciding the answer. RUN_DEPTH has now
    # been outgrown twice, and both times the only symptom was cells quietly
    # reading ⬜ "never tested" — the walk stopped mid-discovery and the page
    # reported the shortfall as fact. If the oldest run we looked at was still
    # handing us cells we had not seen, there is no reason to believe the next
    # one would not have too, so the depth is a lower bound, not a sweep.
    #
    # The test is `walked`, not len(runs): the fetch is deliberately wider than
    # the window (FETCH_DEPTH) so that in-flight runs cannot eat slots, so
    # len(runs) says nothing about whether the walk was cut short. Only hitting
    # the RUN_DEPTH cap does.
    if deepest_was_new and walked >= RUN_DEPTH:
        print(
            f"warning: {workflow}: the oldest of {walked} completed runs examined "
            "still contained results not seen in any newer run, so RUN_DEPTH is "
            "cutting the walk short and cells may read as never tested when "
            "they have in fact been tested. Raise RUN_DEPTH.",
            file=sys.stderr,
        )
    return found, full_sweep_date


def latest_results(workflow: str, name_re: str) -> dict[str, tuple[str, str, str]]:
    """Newest result per matching job name across recent completed runs."""
    return _collect_latest_results(workflow, name_re)[0]


def overlay_tags() -> set[str]:
    """Published live-overlay tags, digest tags excluded.

    live-overlay.yml pushes <publish destination>/live-overlay. Only GHCR's
    token and tag-list API is spoken here, so another registry reads as no
    overlays (with a warning) rather than a failed run.
    """
    registry, namespace = registry_and_namespace()
    if registry != "ghcr.io":
        print(
            f"warning: live-overlay tags are listed through GHCR's API; "
            f"{registry}/{namespace}/live-overlay is not read",
            file=sys.stderr,
        )
        return set()
    token_url = (
        f"https://ghcr.io/token?scope=repository:{namespace}/live-overlay:pull"
    )
    with urllib.request.urlopen(token_url, timeout=30) as resp:
        token = json.load(resp)["token"]
    req = urllib.request.Request(
        f"https://ghcr.io/v2/{namespace}/live-overlay/tags/list",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        tags = json.load(resp).get("tags") or []
    return {t for t in tags if not t.startswith("sha256-")}


_BASELINE_CACHE: tuple[list[dict], str, str] | None = None


def _baseline_cells() -> tuple[list[dict], str, str]:
    """The newest trustworthy desktop-contract-baseline artifact, once.

    contract_results() and omissions_results() read the same all.json — the
    sweep records both axes from one image pull — so download it once per
    invocation rather than once per axis.

    A FAILED sweep run is read too, and that is deliberate. The sweep fails
    whenever any cell is not passing, which is the normal state of a matrix
    being worked on; requiring conclusion == "success" meant the freshest
    real measurements were discarded for being unflattering, and the whole
    no_silent_omissions axis read "0 of 51 cells read" while 51 cell jobs
    were measuring their images nightly and succeeding.

    Trust still has to be earned per artifact, not assumed: the sweep writes
    all.json only after its own reconciliation proves every dispatched cell
    is accounted for, so the file's presence is the assertion that the table
    adds up. An unreconciled run uploads baseline.md alone and is skipped by
    the all_json.exists() check below, as is a run that never got far enough
    to upload anything. Cancelled and in-flight runs stay out entirely.
    """
    global _BASELINE_CACHE
    if _BASELINE_CACHE is not None:
        return _BASELINE_CACHE
    runs = gh_json_required(
        "run", "list", "--repo", REPO, "--workflow",
        "desktop-contract-sweep.yml", "--limit", "10",
        "--json", "databaseId,createdAt,status,conclusion",
    )
    eligible = False
    for run in runs:
        if run.get("status") != "completed":
            continue
        if run.get("conclusion") not in ("success", "failure"):
            continue
        eligible = True
        run_id, date = str(run["databaseId"]), run["createdAt"][:10]
        with tempfile.TemporaryDirectory() as tmp:
            try:
                subprocess.run(
                    ["gh", "run", "download", run_id, "--repo", REPO,
                     "--name", "desktop-contract-baseline", "--dir", tmp],
                    capture_output=True, text=True, check=True,
                )
            except subprocess.CalledProcessError:
                continue
            all_json = Path(tmp) / "all.json"
            if not all_json.exists():
                continue
            cells = json.loads(all_json.read_text())
            if not cells:
                continue
            _BASELINE_CACHE = (cells, date, run_id)
            return _BASELINE_CACHE
    if eligible:
        raise RuntimeError(
            "desktop-contract-sweep has completed runs but no usable "
            "desktop-contract-baseline artifact; refusing an empty snapshot"
        )
    _BASELINE_CACHE = ([], "", "")
    return _BASELINE_CACHE


def omissions_results() -> dict[str, tuple[str, str, str]]:
    """Per-cell no_silent_omissions verdict from the sweep's baseline.

    Same artifact as contract_results(), different field: the sweep runs
    checks/verify-package-wishlist.sh against every published image it pulls
    (green criterion 8). Cells from artifacts that predate the field, and
    cells whose image was never read (missing/error/lost), score untested —
    absence of evidence, per the same #1730 rule as everywhere else.
    """
    cells, date, run_id = _baseline_cells()
    out: dict[str, tuple[str, str, str]] = {}
    for c in cells:
        verdict = c.get("omissions_status")
        if verdict in ("pass", "fail"):
            out[c["cell"]] = (
                "success" if verdict == "pass" else "failure", date, run_id
            )
    return out


_PARITY_CACHE: tuple[list[dict], str, str] | None = None


def parity_results() -> dict[str, tuple[str, str, str]]:
    """Per-cell parity verdict from package-parity.yml's baseline artifact.

    ok → success; BROKEN/suspect → failure (a desktop adding fewer than the
    floor of packages over its base is below the bar even when it isn't the
    zero-added #858 case); unmeasured cells yield nothing — cell() renders ⬜.
    """
    global _PARITY_CACHE
    if _PARITY_CACHE is None:
        runs = gh_json_required(
            "run", "list", "--repo", REPO, "--workflow", "package-parity.yml",
            "--limit", "10", "--json", "databaseId,createdAt,status,conclusion",
        )
        eligible = False
        _PARITY_CACHE = ([], "", "")
        for run in runs:
            if run.get("status") != "completed" or run.get("conclusion") != "success":
                continue
            eligible = True
            run_id, date = str(run["databaseId"]), run["createdAt"][:10]
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    subprocess.run(
                        ["gh", "run", "download", run_id, "--repo", REPO,
                         "--name", "package-parity-baseline", "--dir", tmp],
                        capture_output=True, text=True, check=True,
                    )
                except subprocess.CalledProcessError:
                    continue
                parity_json = Path(tmp) / "parity.json"
                if not parity_json.exists():
                    continue
                _PARITY_CACHE = (
                    json.loads(parity_json.read_text()), date, run_id
                )
                break
        if eligible and not _PARITY_CACHE[0]:
            raise RuntimeError(
                "package-parity has completed runs but no usable "
                "package-parity-baseline artifact; refusing an empty snapshot"
            )
    cells, date, run_id = _PARITY_CACHE
    out: dict[str, tuple[str, str, str]] = {}
    for c in cells:
        verdict = c.get("verdict", "")
        if verdict == "ok":
            out[c["cell"]] = ("success", date, run_id)
        elif verdict.startswith(("BROKEN", "suspect")):
            out[c["cell"]] = ("failure", date, run_id)
    return out


def contract_results() -> dict[str, tuple[str, str, str]]:
    """Newest per-cell verdict from desktop-contract-sweep.yml (tunaOS#858).

    Deliberately NOT built on latest_results(): that helper reads a job's
    GitHub *conclusion* as the pass/fail signal, which is exactly wrong here.
    desktop-contract-sweep.yml's per-cell step runs under `set +e` on purpose
    ("a contract failure is data, not an error" — see its own comment, and
    sweep 30627663051, where the opposite bug silently dropped seven real
    failures from the baseline) specifically so a failing contract does not
    read as infrastructure trouble. That means every dispatched job's
    `conclusion` is "success" whether its cell passed, failed, or found no
    image at all — reading it the way LUKS/installer-smoke are read would
    make marlin:kde-style failures render as a green ✅ in this very document,
    which is worse than the missing section this function replaces: a status
    page that actively lies is worse than one with a known gap.

    The real per-cell verdict lives where the workflow's own `collate` job
    puts it — the `desktop-contract-baseline` artifact's `all.json`, already
    built for exactly this purpose. Read that instead.

    Returns {cell: (status, iso_date, run_id)} with status one of this
    workflow's five real outcomes (pass/fail/missing/error/lost) — not
    translated to success/failure here, so callers can tell "no image
    published" apart from "published and broken" if they need to.
    """
    cells, date, run_id = _baseline_cells()
    return {c["cell"]: (c["status"], date, run_id) for c in cells}


def load_green_criteria(path: Path = GREEN_CRITERIA) -> list[dict]:
    """The criteria roster. PyYAML only — this file has anchors-free simple
    structure, but hand-parsing it would mean two parsers to keep honest;
    matrix-status.yml pip-installs pyyaml before running this script."""
    try:
        import yaml
    except ImportError:
        sys.exit("green-criteria.yml needs PyYAML: pip install pyyaml")
    return yaml.safe_load(path.read_text())["criteria"]


def build_stage_results() -> dict[str, dict]:
    """Per-CELL Promote and Gate outcomes, each from the newest conclusive
    build run that actually asserted that cell.

    This used to take one run view per variant, on the premise that "a build
    run asserts its whole matrix at once, so the newest conclusive run IS the
    current state of every cell it scheduled". A flavor-filtered
    workflow_dispatch breaks that premise, and build-<variant>.yml offers one.
    On 2026-09-13 a single-flavor dispatch rebuilt bonito:gnome-t2 by itself;
    it became the newest conclusive run, and every other bonito cell scored
    untested — fifteen cells that had promoted successfully hours earlier and
    were still the published tags. Treating a targeted rebuild as a verdict on
    the cells it never scheduled is the tunaOS#1730 conflation wearing a new
    hat: "this run did not assert the cell" is not "the cell regressed".

    Nothing stale is laundered green. Runs are walked newest first and a cell
    is fixed by the FIRST conclusive Promote -- or failed Gate, which is what
    skips a Promote -- it finds, so a fresh failure always beats an older
    success; only cells no recent run asserted reach
    further back. The Gate is read from that same run, so one cell's builds
    and boots verdicts always describe one image.
    """
    out: dict[str, dict] = {}
    configured = _matrix("build_image", desktops_only=False)
    for variant in sorted(configured):
        # Required, not `or []`: a failed list is not "no runs" (see
        # gh_json_required). A variant with genuinely no runs returns [].
        runs = main_runs(f"build-{variant}.yml", limit=BUILD_RUN_LIMIT)
        conclusive = [
            r for r in within_build_window(runs)
            if r.get("conclusion") in ("success", "failure")
        ]
        if not conclusive:
            out[variant] = {"jobs": {}, "date": "", "run_id": "", "cell_run": {}, "not_run": {}}
            continue
        flavors = set(configured[variant])
        jobs: dict[tuple[str, str], str] = {}
        cell_run: dict[str, tuple[str, str]] = {}
        # flavor -> {arch: digest}: what the scoring run's Gate tested, and
        # what its Promote published (the cell's current digest).
        gate_tested: dict[str, dict[str, str]] = {}
        promoted: dict[str, dict[str, str]] = {}
        # flavor -> step_branding() record of the scoring run's Gate, so the
        # branding verdict describes the image the boots verdict describes.
        branding: dict[str, dict] = {}
        # flavor -> step_contract() record of the scoring run's Desktop
        # contract job, plus that run's date and id.
        contract: dict[str, dict] = {}
        unreadable: list[dict] = []
        for run in conclusive:
            if flavors <= set(cell_run):
                break
            run_id = str(run["databaseId"])
            listed = run_jobs(run_id)
            # A run whose jobs no query can read is skipped, not fatal: the
            # cells it asserted fall to the next run that asserted them. It
            # is named in the log, and if any cell is still unscored once the
            # walk ends, the skipped run may have held its verdict, so the
            # refresh raises below rather than scoring that cell untested --
            # unless the cell did not exist at the commit the run built.
            if listed is None:
                print(
                    f"warning: build-{variant}.yml run {run_id}: jobs "
                    "unreadable after every attempt; skipping it, so its "
                    "cells are scored from older runs",
                    file=sys.stderr,
                )
                unreadable.append(run)
                continue
            # A completed build run always has jobs (generate_matrix at the
            # least). An empty list is a bad answer, not a run that built
            # nothing, and reading it as one skips to an older run.
            if not listed:
                raise RuntimeError(
                    f"gh run view {run_id} returned no jobs for a "
                    f"completed build-{variant}.yml run; refusing to skip it"
                )
            per_run: dict[tuple[str, str], str] = {}
            per_run_digest: dict[tuple[str, str], dict[str, str]] = {}
            per_run_branding: dict[str, dict] = {}
            per_run_contract: dict[str, dict] = {}
            for job in listed:
                m = re.search(
                    r" / (?P<flavor>[^/]+) / (?P<stage>Promote|Gate|Desktop contract)$",
                    job.get("name", ""),
                )
                if not m:
                    continue
                if m["stage"] == "Desktop contract":
                    record = step_contract(job)
                    if record:
                        per_run_contract[m["flavor"]] = record
                    continue
                key = (m["flavor"], m["stage"])
                conclusion = job.get("conclusion") or ""
                # Two jobs can share a display name for one cell: the desktop
                # Gate (skipped on base) and the base Gate (skipped on
                # desktops) both render as "base / Gate". A real verdict must
                # never be overwritten by its skipped twin, and job order must
                # not decide.
                if key in per_run and conclusion not in ("success", "failure"):
                    continue
                per_run[key] = conclusion
                marker = "promoted-digest" if m["stage"] == "Promote" else "tested-digest"
                digest = step_digest(job, marker)
                if digest:
                    per_run_digest[key] = digest
                if m["stage"] == "Gate":
                    record = step_branding(job)
                    if record:
                        per_run_branding[m["flavor"]] = record
            for flavor in flavors - set(cell_run):
                promote = per_run.get((flavor, "Promote"))
                gate = per_run.get((flavor, "Gate"))
                # A failed Gate is a verdict too, and it is the one that
                # SKIPS Promote. Requiring a conclusive Promote alone meant a
                # cell whose Gate fails every night was never scored: the walk
                # stepped past each red run and the cell read untested with no
                # run at all (hummingbird:gnome, run 35938968035 -- Gate
                # failure, Promote skipped, provenance empty). Worse, an
                # older green Promote inside the 10-run window would have been
                # read instead of the newer red Gate. A skipped Promote behind a PASSING or skipped Gate
                # is still not a verdict, and the walk keeps going.
                if promote not in ("success", "failure") and gate != "failure":
                    continue
                cell_run[flavor] = (run["createdAt"][:10], str(run["databaseId"]))
                if promote in ("success", "failure"):
                    jobs[(flavor, "Promote")] = promote
                if (flavor, "Gate") in per_run:
                    jobs[(flavor, "Gate")] = gate
                if (flavor, "Gate") in per_run_digest:
                    gate_tested[flavor] = per_run_digest[(flavor, "Gate")]
                if flavor in per_run_branding:
                    branding[flavor] = per_run_branding[flavor]
                # The scoring run's Desktop contract, so its verdicts describe
                # the image this run promoted.
                if flavor in per_run_contract:
                    contract[flavor] = {
                        **per_run_contract[flavor],
                        "date": run["createdAt"][:10],
                        "run_id": str(run["databaseId"]),
                    }
                # Only a successful Promote moved the bare tags; its marker
                # is the cell's current digest (tunaOS#3381 decision).
                if promote == "success" and (flavor, "Promote") in per_run_digest:
                    promoted[flavor] = per_run_digest[(flavor, "Promote")]
        # A skipped run can only have held the verdict of a cell its own
        # commit configured. A cell added after it (gnome-x13s, in the pull
        # request that adds it, behind run 39630438457) cannot be in it, so it
        # is not run -- said explicitly, with the reason. A cell that existed
        # then, or whose existence the checkout cannot settle, still refuses.
        not_run: dict[str, str] = {}
        refused: list[str] = []
        # run id -> (head SHA, flavors its commit built, or None if unknown)
        built_then = {
            str(run["databaseId"]): (run.get("headSha"), built_flavors_at(run.get("headSha"), variant))
            for run in unreadable
        }
        for flavor in sorted(flavors - set(cell_run)) if unreadable else []:
            if any(built is None or flavor in built for _, built in built_then.values()):
                refused.append(flavor)
                continue
            not_run[flavor] = "not configured at the commit of unreadable run(s) " + ", ".join(
                f"{run_id} ({sha[:12]})" for run_id, (sha, _) in built_then.items()
            ) + ", so none of them can hold its verdict"
            print(f"note: build-{variant}.yml {flavor}: {not_run[flavor]}; "
                  "scored not run", file=sys.stderr)
        if refused:
            raise RuntimeError(
                f"build-{variant}.yml run(s) {', '.join(built_then)} could not "
                f"be read and {', '.join(refused)} has no verdict "
                "from a readable run; refusing to score it as untested"
            )
        out[variant] = {
            "jobs": jobs,
            # The variant's newest conclusive run, for cells that no run
            # asserted and so have no run of their own to name.
            "date": conclusive[0]["createdAt"][:10],
            "run_id": str(conclusive[0]["databaseId"]),
            # flavor -> (date, run_id) of the run that scored THAT cell.
            "cell_run": cell_run,
            # flavor -> why no run can score it (see the refusal above).
            "not_run": not_run,
            "tested": gate_tested,
            "promoted": promoted,
            "branding": branding,
            "contract": contract,
        }
    return out


def bind_build_contract(
    stage: dict, contract: dict, omissions: dict, parity: dict, tested: dict,
) -> list[str]:
    """Score desktop, no_silent_omissions and parity from the build's own
    Desktop contract job where the daily sweeps read an older image.

    The sweeps read the bare tags once a day. A nightly build that promotes
    after them leaves every one of those three verdicts bound to the previous
    image, so digest binding withdraws them and the cell reads untested the
    whole day, though the same checks passed on the promoted image before
    Promote ran (2026-12-06: 11 bonito, marlin, sailfin and skipjack desktop
    cells untested on exactly that). Here the build's verdict replaces the
    sweep's only when the build tested the cell's promoted digest and the
    sweep did not, so a sweep verdict on the current image, pass or fail,
    always stands. contract, omissions and parity are success/failure
    results, as composite_section() takes them; they and tested are updated
    in place. Returns the cell axes moved, for the log.
    """
    axes = (
        ("desktop", contract),
        ("no_silent_omissions", omissions),
        ("parity", parity),
    )
    # One dict per axis: the caller may hand the same baseline map to two
    # axes (desktop and no_silent_omissions share the sweep's all.json), and
    # binding one must not bind the other.
    for axis, _ in axes:
        tested[axis] = dict(tested.get(axis) or {})
    moved: list[str] = []
    for variant, view in sorted(stage.items()):
        promoted_by_flavor = view.get("promoted") or {}
        for flavor, record in sorted((view.get("contract") or {}).items()):
            promoted = promoted_by_flavor.get(flavor)
            cell = f"{variant}:{flavor}"
            if not promoted or matrix_evaluator.digest_binding(
                record.get("digest"), promoted, True
            )[0] != matrix_evaluator.DIGEST_MATCH:
                continue
            for axis, results in axes:
                verdict = record.get(axis)
                if verdict not in ("success", "failure"):
                    continue
                bound = tested.setdefault(axis, {})
                if matrix_evaluator.digest_binding(
                    bound.get(cell), promoted, True
                )[0] == matrix_evaluator.DIGEST_MATCH:
                    continue
                results[cell] = (verdict, record["date"], record["run_id"])
                bound[cell] = record["digest"]
                moved.append(f"{cell} {axis}")
    return moved


# Kept under its old name: the collectors and tests call it here.
_stage_verdict = matrix_evaluator.stage_verdict


def _axis_from_results(results: dict, key: str) -> str:
    hit = results.get(key)
    return _stage_verdict(hit[0] if hit else None)


# bootc-lifecycle job names carry an arch suffix, and the beta lane adds a
# display-only "BETA " prefix. The collector uses a prefix-neutral identity for
# full-sweep coverage. Lifecycle scoring accepts unprefixed validating jobs from
# either lane's historical routing, but never beta existence probes.
_LIFECYCLE_NAME = re.compile(
    r"^(?:BETA\s+)?(?P<cell>[a-z0-9-]+:[a-z0-9-]+)\s+\((?P<arch>[a-z0-9]+)\)$"
)


def lifecycle_job_key(name: str) -> str | None:
    """Canonical job identity, preserving the architecture and dropping BETA."""
    match = _LIFECYCLE_NAME.match(name)
    if not match:
        return None
    return f"{match.group('cell')} ({match.group('arch')})"


def lifecycle_sweep_job_key(name: str) -> str | None:
    """Return only real lifecycle validations for full-sweep coverage."""
    if name.startswith("BETA "):
        return None
    return lifecycle_job_key(name)


def _result_order(hit: tuple[str, str, str]) -> tuple[str, int | str]:
    try:
        run_id: int | str = int(hit[2])
    except (TypeError, ValueError):
        run_id = hit[2]
    return hit[1], run_id


def _newest_lifecycle_jobs(
    raw_results: dict[str, tuple[str, str, str]],
) -> dict[str, tuple[str, tuple[str, str, str]]]:
    """job key -> (job name, hit) of the newest validation per architecture."""
    allowed = lifecycle_validation_jobs()
    newest_by_job: dict[str, tuple[str, tuple[str, str, str]]] = {}
    for name, hit in raw_results.items():
        # A successful BETA job only proves that a tag exists. It must not
        # replace a lifecycle validation, even if the cell changed lanes.
        if name.startswith("BETA "):
            continue
        job_key = lifecycle_job_key(name)
        if job_key is None or job_key not in allowed:
            continue
        previous = newest_by_job.get(job_key)
        if previous is None or _result_order(hit) > _result_order(previous[1]):
            newest_by_job[job_key] = (name, hit)
    return newest_by_job


def lifecycle_results(
    raw_results: dict[str, tuple[str, str, str]] | None = None,
) -> dict[str, tuple[str, str, str]]:
    """Newest unprefixed validation per cell, worst-of-architectures."""
    if raw_results is None:
        raw_results = latest_results("bootc-lifecycle.yml", r":")
    merged: dict[str, tuple[str, str, str]] = {}
    for job_key, (_, hit) in _newest_lifecycle_jobs(raw_results).items():
        cell = job_key.rsplit(" (", 1)[0]
        prev = merged.get(cell)
        if prev is None or (prev[0] == "success" and hit[0] == "failure"):
            merged[cell] = hit
    return merged


def lifecycle_tested_digests(
    raw_results: dict[str, tuple[str, str, str]],
) -> dict[str, dict[str, str]]:
    """cell -> {arch: digest} across the jobs lifecycle_results() scores.

    The cell verdict is worst-of-architectures, so it speaks for every
    architecture's image: each job must have recorded its digest, or the
    cell's tested digest is unknown.
    """
    digests: dict[str, dict[str, str]] = {}
    unknown: set[str] = set()
    for job_key, (name, hit) in _newest_lifecycle_jobs(raw_results).items():
        cell = job_key.rsplit(" (", 1)[0]
        digest = JOB_DIGESTS.get((hit[2], name))
        if not digest:
            unknown.add(cell)
            continue
        digests.setdefault(cell, {}).update(digest)
    return {cell: d for cell, d in digests.items() if cell not in unknown}


def results_tested_digests(results: dict) -> dict[str, dict[str, str]]:
    """result key -> {arch: digest} for job-conclusion results (LUKS, smoke)."""
    return {
        name: JOB_DIGESTS[(hit[2], name)]
        for name, hit in results.items()
        if (hit[2], name) in JOB_DIGESTS
    }


def load_digest_cutover(path: Path = GREEN_CRITERIA) -> str | None:
    """green-criteria.yml digest_binding.unknown_downgrades_from, or None."""
    import yaml

    spec = yaml.safe_load(path.read_text()) or {}
    value = (spec.get("digest_binding") or {}).get("unknown_downgrades_from")
    return None if value is None else str(value)


def composite_section(criteria, stage, contract, luks, smoke, lifecycle,
                      omissions, parity, today: datetime.date | str | None = None,
                      install_matrix: dict[str, set[str]] | None = None,
                      tested: dict[str, dict] | None = None,
                      digest_unknown_downgrades_from: str | None = None):
    """The bar itself: one table scored against the blocking criteria.

    This function does the I/O and the Markdown. It reads the cell matrices
    from build-config.yml, hands them with the collected evidence to the pure
    evaluator in scripts/matrix_evaluator.py, and renders what comes back. The
    scoring rules (applicability, freshness, scope, the composite rule) are
    in matrix_evaluator.evaluate_composite().

    tested maps axis -> evidence key -> {arch: digest} for the result axes;
    the Gate's tested digest and the Promote digest come from `stage`.
    """
    desktops = _matrix("build_image", desktops_only=True)
    matrices = matrix_evaluator.CellMatrices(
        published=_matrix("build_image", desktops_only=False),
        desktops=desktops,
        isos=iso_matrix(),
        install=install_matrix if install_matrix is not None else desktops,
        # Cells tunaos.toml builds once a week keep their evidence a week.
        weekly=tunaos_config.weekly_cells(tunaos_config.load()),
    )
    tested = {axis: dict(keys) for axis, keys in (tested or {}).items()}
    promoted: dict[str, dict[str, str]] = {}
    for variant, vstage in stage.items():
        for flavor, digest in (vstage.get("tested") or {}).items():
            tested.setdefault("boots", {})[f"{variant}:{flavor}"] = digest
        for flavor, digest in (vstage.get("promoted") or {}).items():
            promoted[f"{variant}:{flavor}"] = digest
    evidence = matrix_evaluator.AxisEvidence(
        stage=stage, contract=contract, luks=luks, smoke=smoke,
        lifecycle=lifecycle, omissions=omissions, parity=parity,
        tested=tested, promoted=promoted,
    )
    result = matrix_evaluator.evaluate_composite(
        criteria, matrices, evidence, REPO, today,
        digest_unknown_downgrades_from,
    )
    blocking, advisory = result.blocking, result.advisory
    unimplemented = result.unimplemented
    green, total = result.green, result.total

    glyph = {"pass": PASS, "fail": FAIL, "untested": UNTESTED}

    def rendered_verdict(variant: str, flavor: str) -> str:
        cell = f"{variant}:{flavor}"
        symbol = glyph[result.verdicts[cell]]
        url = result.evidence.get(cell)
        return f"[{symbol}]({url})" if url else symbol

    rows = ["| Variant | " + " | ".join(DESKTOPS) + " |",
            "|---|" + ":--:|" * len(DESKTOPS)]
    for variant in sorted(desktops):
        cells = [
            rendered_verdict(variant, d) if d in desktops[variant] else NA
            for d in DESKTOPS
        ]
        rows.append(f"| **{variant}** | " + " | ".join(cells) + " |")

    lines = [
        "## Composite green — the bar",
        "",
        (
            "`.github/green-criteria.yml` sets the bar. A cell is green only "
            "when every criterion that blocks it, and applies to it, has a "
            "current affirmative result. A criterion that nobody ran, nobody "
            "asserted, or that CI skipped renders \u2b1c, and it does not "
            "count as satisfied. These criteria block today: "
            + ", ".join(f"`{c}`" for c in blocking)
            + ". These are advisory — the sections below measure them, and "
            "they do not block yet: "
            + ", ".join(f"`{c}`" for c in advisory)
            + ". Unimplemented: "
            + ", ".join(f"`{c}`" for c in unimplemented)
            + ". To graduate a criterion, edit `enforcement:` in that file. "
            "This table and the README count then tighten with no code change."
        ),
        "",
        f"**{green} of {total}** published cells are composite-green.",
        "",
    ] + rows + [
        "",
        (
            "Cells outside the desktop columns (base, hwe, nvidia and friends) "
            "are in the count above but not the table; only `builds` applies "
            "to them today."
        ),
        "",
        (
            "Per-cell provenance \u2014 which run asserted which criterion, when \u2014 "
            "is machine-readable in "
            "[matrix-provenance.json](matrix-provenance.json), regenerated "
            "with this document."
        ),
        "",
    ]
    withdrawn = digest_downgrades(result.provenance)
    if withdrawn:
        # One line, so VOLATILE_LINE can mask it: which cells a run moves
        # here is live state, like the provenance rows.
        lines += [
            "Digest binding withdrew these results from the composite: "
            + ", ".join(f"`{cell}` {axis} ({reason})" for cell, axis, reason in withdrawn)
            + ". `digest-mismatch`: the run tested another image than the "
            "cell's promoted digest. `digest-unknown`: the run recorded no "
            "tested digest.",
            "",
        ]
    # The escaped square renders literally otherwise.
    lines = [l.replace("\u2b1c", UNTESTED) for l in lines]
    return lines, green, total, result.provenance


def digest_downgrades(provenance: dict) -> list[tuple[str, str, str]]:
    """(cell, axis, reason) for every axis result digest binding withdrew."""
    return sorted(
        (cell, axis, record["downgrade_reason"])
        for cell, axes in provenance.items()
        for axis, record in axes.items()
        if record.get("downgrade_reason")
    )


def omissions_section(lmatrix, omissions) -> list[str]:
    """Green criterion 8 as its own axis section (see omissions_results)."""
    om_key = lambda v, d: f"{v}:{d}"                   # noqa: E731
    total, tested, passed = tally(lmatrix, omissions, om_key)
    return [
        "## Silent omissions",
        "",
        f"**{passed} of {total}** cells clean "
        f"({tested} read, {total - tested} never read).",
        "",
        (
            "Green criterion 8 (`no_silent_omissions`): the sweep runs "
            "`checks/verify-package-wishlist.sh` against every published image "
            "it pulls. That is the same gate new builds pass at build time. So "
            "an image that drops a package in silence, outside "
            "`package-miss-allowlist.txt`, reads ❌ here even when it predates "
            "the gate. A cell whose image the sweep never read — no image, a "
            "pull error, a lost job — is ⬜, not clean."
        ),
        "",
    ] + desktop_table(lmatrix, omissions, om_key) + [""]


def parity_section(lmatrix, parity) -> list[str]:
    """Green criterion 7's first cadence (see parity_results)."""
    pkey = lambda v, d: f"{v}:{d}"                     # noqa: E731
    total, tested, passed = tally(lmatrix, parity, pkey)
    return [
        "## Package parity",
        "",
        f"**{passed} of {total}** cells at parity "
        f"({tested} measured, {total - tested} never measured).",
        "",
        (
            "Green criterion 7 (`parity`), first cadence: `package-parity.yml` "
            "runs `scripts/package-parity.sh --audit` daily, and audits every "
            "desktop package set against its own base. That shape exposes a "
            "build that applies no desktop at all (#858). ❌ covers BROKEN (no "
            "more packages than the base) and suspect (fewer than 25 added). "
            "A diff against each variant upstream reference comes next, and "
            "nothing asserts it yet."
        ),
        "",
    ] + desktop_table(lmatrix, parity, pkey) + [""]


def branding_record(stage: dict, variant: str, flavor: str) -> dict:
    """One cell's runtime branding provenance, from its scoring run's Gate.

    status is the Gate's branding step (ok/fail/absent); a conclusive Gate
    with no parsable step is "absent" (the image predates the checker or the
    marker never arrived); no conclusive Gate at all is "untested". Only ok
    is a pass: absent renders and counts as not tested.
    """
    vstage = stage.get(variant, {})
    marker = (vstage.get("branding") or {}).get(flavor)
    gate = (vstage.get("jobs") or {}).get((flavor, "Gate"))
    ran = marker is not None or gate in ("success", "failure")
    date, rid = (vstage.get("cell_run") or {}).get(flavor, ("", "")) if ran else ("", "")
    status = marker["status"] if marker else ("absent" if ran else "untested")
    run = matrix_evaluator.run_url(REPO, rid)
    return {
        "verdict": {"ok": "pass", "fail": "fail"}.get(status, "untested"),
        "status": status,
        "failed": list(marker["failed"]) if marker else [],
        "date": date if run else "",
        "run": run,
        "evidence": f"{run}#artifacts" if run else "",
    }


def branding_section(cells, desktop_matrix, stage) -> tuple[list[str], dict[str, dict]]:
    """Runtime branding per cell: a reported axis, outside the composite.

    cells is every scored cell (the provenance keys), so the headline counts
    the same cells matrix-provenance.json records under "branding".
    """
    records = {cell: branding_record(stage, *cell.split(":", 1)) for cell in sorted(cells)}
    total = len(records)
    passed = sum(r["verdict"] == "pass" for r in records.values())
    reported = sum(r["verdict"] != "untested" for r in records.values())
    glyph = {"pass": PASS, "fail": FAIL, "untested": UNTESTED}

    def rendered(variant: str, flavor: str) -> str:
        record = records.get(f"{variant}:{flavor}") or branding_record(stage, variant, flavor)
        symbol = glyph[record["verdict"]]
        return f"[{symbol}]({record['evidence']})" if record["evidence"] else symbol

    rows = ["| Variant | " + " | ".join(DESKTOPS) + " |",
            "|---|" + ":--:|" * len(DESKTOPS)]
    for variant in sorted(desktop_matrix):
        row = [rendered(variant, d) if d in desktop_matrix[variant] else NA for d in DESKTOPS]
        rows.append(f"| **{variant}** | " + " | ".join(row) + " |")
    lines = [
        "## Branding",
        "",
        f"**{passed} of {total}** cells pass the runtime brand checks "
        f"({reported} reported, {total - reported} absent or never tested).",
        "",
        (
            "The Gate boots each image and reads the brand verdict from its "
            "serial console. The image checks os-release, the hostname, boot "
            "entries, the EFI label, the initramfs splash, flatpak remotes, "
            "fastfetch, `/etc/issue` and the applied desktop look. "
            f"{UNTESTED} means no verdict arrived: the image predates the "
            "checker, or the marker never reached the console. This page "
            "reports the axis, but the composite ignores it. It is not a "
            "green criterion."
        ),
        "",
    ] + rows + [
        "",
        "Cells outside the desktop columns are in the count above but not the table.",
        "",
    ]
    failures = [
        f"[`{cell}`]({r['run']}) ({', '.join(r['failed']) or 'no check ids recorded'})"
        for cell, r in records.items()
        if r["verdict"] == "fail"
    ]
    if failures:
        # One line, so VOLATILE_LINE can mask it: which cells fail is live state.
        lines += ["Branding failures: " + ", ".join(failures) + ".", ""]
    return lines, records


def cell(results: dict, key: str, in_matrix: bool) -> str:
    """A real result always wins over "not built".

    sailfin has build_iso: false everywhere yet is covered by LUKS E2E. Keying
    the table purely off build_iso silently dropped four tested cells — the
    exact class of omission this document exists to prevent.
    """
    hit = results.get(key)
    if hit:
        return PASS if hit[0] == "success" else FAIL
    return UNTESTED if in_matrix else NA


def variants_in_scope(matrix, results) -> list[str]:
    """ISO-building variants, plus any variant a run actually exercised."""
    seen = set(matrix)
    for key in results:
        seen.add(key.replace("LUKS ", "").split(":")[0])
    return sorted(seen)


def desktop_table(matrix, results, key_fmt) -> list[str]:
    rows = ["| Variant | " + " | ".join(DESKTOPS) + " |",
            "|---|" + ":--:|" * len(DESKTOPS)]
    for variant in variants_in_scope(matrix, results):
        cells = [
            cell(results, key_fmt(variant, d), d in matrix.get(variant, set()))
            for d in DESKTOPS
        ]
        rows.append(f"| **{variant}** | " + " | ".join(cells) + " |")
    return rows


def tally(matrix, results, key_fmt):
    """Count only cells build-config actually schedules.

    A stale result for a cell the matrix no longer declares used to be counted,
    because `hit` alone was enough to enter the denominator. Iterate every
    declared flavor rather than only the five desktop columns: install
    coverage includes image-only overlays.

    This does NOT hide a failing cell. A cell build-config still declares is
    counted whether it passes, fails or has never run.
    """
    total = tested = passed = 0
    for variant, flavors in matrix.items():
        for flavor in flavors:
            hit = results.get(key_fmt(variant, flavor))
            total += 1
            if hit:
                tested += 1
                if hit[0] == "success":
                    passed += 1
    return total, tested, passed


def undeclared_tally(configured_matrix, results, key_fmt):
    """Stale results for cells no longer declared by build-config.

    Deliberately reported rather than dropped: a flavour that disappears from
    build-config while red must not simply stop being mentioned. Returns the
    "variant:flavor" names so the disclosure can say which, and so the count
    reaching zero is checkable.
    """
    stale = []
    for raw_key, hit in results.items():
        if not hit:
            continue
        cell_key = raw_key.removeprefix("LUKS ")
        if ":" not in cell_key:
            continue
        variant, flavor = cell_key.split(":", 1)
        if flavor not in configured_matrix.get(variant, set()):
            stale.append(cell_key)
    return sorted(set(stale))


def excluded_tally(configured_matrix, scheduled_matrix, results, key_fmt):
    """Historical results for configured cells filtered from the LUKS matrix."""
    excluded = []
    for raw_key, hit in results.items():
        if not hit:
            continue
        cell_key = raw_key.removeprefix("LUKS ")
        if ":" not in cell_key:
            continue
        variant, flavor = cell_key.split(":", 1)
        if (
            flavor in configured_matrix.get(variant, set())
            and flavor not in scheduled_matrix.get(variant, set())
        ):
            excluded.append(cell_key)
    return sorted(set(excluded))


def installer_grid(config: dict) -> list[str]:
    """The cells a scheduled image-installer.yml run tests.

    The same selection as `scripts/installer-e2e/matrix.py --grid`.
    """
    cells = tunaos_config.installer_medium_policy().cells(config, promoted_only=False)
    return [c["cell"] for c in cells
            if "-" not in c["cell"].partition(":")[2] and "amd64" in c["architectures"]]


def image_installer_results_by_cell() -> dict[str, dict]:
    """Newest scheduled image-installer.yml result per cell (tunaOS#5966).

    A run still in progress counts: a cell uploads its artifact once, when it
    is done. Only the Sunday run tests the cells that are not promoted (#5855),
    so ten runs keep the last one in the window all week. A cell that one
    cancelled run did not reach keeps the result of the run before.
    """
    workflow = image_installer_results.WORKFLOW
    config = tunaos_config.load()
    registry, namespace = registry_and_namespace()

    def artifacts_of(run_id):
        pages = gh_json_required(
            "api", "--paginate", "--slurp",
            f"repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")
        return [a for page in pages for a in page["artifacts"]]

    def image_of(cell):
        variant, flavor = cell.split(":", 1)
        return registry, f"{namespace}/{tunaos_config.published_name_tag(config, variant, flavor)[0]}"

    runs = gh_json_required(
        "run", "list", "--repo", REPO, "--workflow", workflow,
        "--branch", "main", "--event", "schedule", "--limit", "10",
        "--json", "databaseId,createdAt")
    # A sibling image (tromso:kde) is not a cell of this board.
    cells = {f"image-installer-{cell.replace(':', '-')}": cell
             for cell in installer_grid(config) if cell.split(":", 1)[0] in config["variants"]}
    return image_installer_results.collect(
        REPO, cells, sorted(runs, key=lambda r: r["createdAt"], reverse=True),
        artifacts_of, image_of)


def image_installer_record(result: dict | None, promoted: dict[str, str] | None) -> dict:
    """One cell's image-installer provenance, bound to the promoted digest."""
    if result is None:
        return {"verdict": "untested", "axes": {}, "failed": [],
                "date": "", "run": "", "evidence": ""}
    run = matrix_evaluator.run_url(REPO, result["run_id"])
    status, reason = matrix_evaluator.digest_binding(result["tested"], promoted, True)
    record = {
        "verdict": result["verdict"], "axes": result["axes"], "failed": result["failed"],
        "date": result["date"], "run": run, "evidence": f"{run}#artifacts",
        "digest_status": status,
    }
    if result["tested"]:
        record["tested_digest"] = result["tested"]
    if promoted:
        record["promoted_digest"] = promoted
    if reason:
        record["downgrade_reason"] = reason
    return record


def image_installer_section(cells, desktop_matrix, stage, results):
    """(headline, section, records): the scheduled installer run per cell.

    A reported axis, outside the composite, like branding. A cell is proven
    installable only while the image its result describes is the promoted one.
    """
    grid = set(installer_grid(tunaos_config.load()))
    records = {}
    for cell in sorted(grid & set(cells)):
        variant, flavor = cell.split(":", 1)
        promoted = (stage.get(variant, {}).get("promoted") or {}).get(flavor)
        records[cell] = image_installer_record(results.get(cell), promoted)

    def proven(record):
        return (record["verdict"] == "pass"
                and record.get("digest_status") == matrix_evaluator.DIGEST_MATCH)

    total = len(records)
    passed = sum(r["verdict"] == "pass" for r in records.values())
    installable = sum(proven(r) for r in records.values())
    rollback = sum(r["axes"].get("lifecycle") == "pass" for r in records.values())
    uncovered = len(set(cells)) - total
    headline = [
        f"**{installable} of {total}** cells with an installer test are proven "
        "installable at their published image; "
        f"{passed} passed in their newest run, on that image or an older one. "
        f"The other {uncovered} published cells have no installer test. "
        "Composite green does not include this: see *Image installer*.",
        "",
    ]

    def rendered(cell: str) -> str:
        record = records.get(cell)
        if record is None:
            return NA
        # A cell that fails before its desktop starts records no image. That
        # failure still shows; only a pass has to name the published image.
        failed = (record["verdict"] == "fail"
                  and record["digest_status"] != matrix_evaluator.DIGEST_MISMATCH)
        symbol = PASS if proven(record) else FAIL if failed else UNTESTED
        return f"[{symbol}]({record['evidence']})" if record["evidence"] else symbol

    lines = [
        "## Image installer",
        "",
        f"**{installable} of {total}** cells proven installable at their published "
        f"image. In the newest run of each cell, {passed} installed and {rollback} "
        "switched and rolled back.",
        "",
        (
            "`image-installer.yml` builds an installer medium and drives it in a "
            "VM, booted once as a CD and once as a USB disk. Promoted cells run "
            "Monday to Saturday, and all grid cells run on Sunday. ✅ means "
            "both lanes passed live boot, the installer pages, "
            "install, unlock, first-boot setup and the desktop check, on the image "
            f"that is published now. {FAIL} means a stage failed, on that image or "
            "before the run could name its image. "
            f"{UNTESTED} means no result, a stage that no "
            "lane could verify, or a result on another image or on one this page "
            "cannot compare with the published one: a cell goes "
            "back to it when the nightly build publishes a new image, until the "
            "next installer run. The switch and rollback stage has its own count "
            "and does not decide the cell. This page reports the axis, but the "
            "composite ignores it. It is not a green criterion yet."
        ),
        "",
        "| Variant | " + " | ".join(DESKTOPS) + " |",
        "|---|" + ":--:|" * len(DESKTOPS),
    ]
    for variant in sorted(desktop_matrix):
        row = " | ".join(rendered(f"{variant}:{d}") for d in DESKTOPS)
        lines.append(f"| **{variant}** | {row} |")
    lines += ["", "Cells outside the desktop columns are in the count above but not the table.", ""]
    failures = [
        f"[`{cell}`]({r['run']}) ({', '.join(r['failed'])})"
        for cell, r in records.items() if r["failed"]
    ]
    if failures:
        # One line, so VOLATILE_LINE can mask it: which cells fail is live state.
        lines += ["Image installer failures: " + ", ".join(failures) + ".", ""]
    dates = sorted({r["date"] for r in records.values() if r["date"]})
    if dates:
        lines += [f"Newest result {dates[-1]}, oldest {dates[0]}.", ""]
    return headline, lines, records


def factory_health_summary(
    provenance: dict,
    generated: str,
    full_sweep_dates=None,
) -> dict:
    """Public headline numbers derived from the same per-cell evidence board.

    Keep this payload in matrix-provenance.json so the README, release notes,
    and website consume one machine-readable answer instead of each
    reinterpreting workflow state. A regression is one failing applicable
    cell/criterion assertion; out-of-scope criteria do not enter any count.
    """
    match = re.search(
        r"\*\*(\d+) of (\d+)\*\* published cells are composite-green", generated
    )
    if not match:
        raise RuntimeError("generated matrix has no composite-green headline")

    criteria = {c["id"]: c for c in load_green_criteria()}
    iso_cells = {
        f"{variant}:{flavor}"
        for variant, flavors in iso_matrix().items()
        for flavor in flavors
    }

    def applicable_results(axis: str):
        criterion = criteria.get(axis)
        for cell_key, axes in provenance.items():
            if axis not in axes:
                continue
            if axis == "iso" and cell_key not in iso_cells:
                continue
            flavor = cell_key.split(":", 1)[-1]
            if criterion and not criterion_scope_allows(criterion, flavor):
                continue
            yield axes[axis]

    def axis_tally(axis: str) -> dict[str, int]:
        verdicts = [result["verdict"] for result in applicable_results(axis)]
        return {
            "passed": sum(verdict == "pass" for verdict in verdicts),
            "tested": sum(verdict != "untested" for verdict in verdicts),
            "total": len(verdicts),
        }

    regressions = {"blocking": 0, "advisory": 0}
    never_tested = 0
    for cell_key, axes in provenance.items():
        flavor = cell_key.split(":", 1)[-1]
        for axis, result in axes.items():
            criterion = criteria.get(axis)
            # A reported axis (branding) is no assertion of the bar, so its
            # absent cells are not "applicable assertions without evidence".
            if criterion is None:
                continue
            if not criterion_scope_allows(criterion, flavor):
                continue
            if result["verdict"] == "untested":
                never_tested += 1
            elif result["verdict"] == "fail" and criterion:
                enforcement = criterion["enforcement"]
                if enforcement in regressions:
                    regressions[enforcement] += 1

    if full_sweep_dates is None:
        full_sweep_dates = FULL_SWEEP_DATES.values()
    summary = {
        "factory_health": {
            "green": int(match.group(1)),
            "total": int(match.group(2)),
        },
        "builds": axis_tally("builds"),
        "boots": axis_tally("boots"),
        "desktop": axis_tally("desktop"),
        "install": axis_tally("install"),
        "iso": axis_tally("iso"),
        "lifecycle": axis_tally("lifecycle"),
        "parity": axis_tally("parity"),
        "branding": axis_tally("branding"),
        "image_installer": {
            **axis_tally("image_installer"),
            "installable": sum(
                axes["image_installer"]["verdict"] == "pass"
                and axes["image_installer"].get("digest_status") == matrix_evaluator.DIGEST_MATCH
                for axes in provenance.values() if "image_installer" in axes
            ),
        },
        "never_tested": never_tested,
        "known_regressions": regressions,
        "last_full_sweep": max((date for date in full_sweep_dates if date), default=""),
    }
    return summary


def build_pair(inputs: dict | None = None) -> tuple[str, dict]:
    # Two different denominators on purpose — each axis is measured against the
    # set of cells that axis actually schedules. Sharing one matrix made the
    # LUKS numbers wrong in both directions: image-only variants were missing
    # from the total, while cells that ship no ISO were counted once a run
    # happened to touch them.
    FULL_SWEEP_DATES.clear()
    JOB_DIGESTS.clear()
    matrix = iso_matrix()
    desktop_matrix = _matrix("build_image", desktops_only=True)
    lmatrix = luks_matrix()
    if inputs is None:
        expected_install_cells = {
            f"{variant}:{flavor}"
            for variant, flavors in lmatrix.items()
            for flavor in flavors
        }
        expected_lifecycle_jobs = lifecycle_sweep_jobs()
        luks, install_sweep = _collect_latest_results(
            "luks-e2e.yml",
            r"^LUKS ",
            expected_install_cells,
            lambda name: name.removeprefix("LUKS "),
        )
        lifecycle_raw, lifecycle_sweep = _collect_latest_results(
            "bootc-lifecycle.yml",
            r":",
            expected_lifecycle_jobs,
            lifecycle_sweep_job_key,
        )
        lifecycle = lifecycle_results(lifecycle_raw)
        FULL_SWEEP_DATES.update(
            {
                "install": install_sweep,
                "lifecycle": lifecycle_sweep,
            }
        )
        # NOT r":" — installer-smoke.yml has TWO jobs per cell and both carry a
        # colon:
        #
        #     build-iso:  name: build ${{ matrix.variant }}:${{ matrix.flavor }}
        #     smoke:      name: ${{ matrix.variant }}:${{ matrix.flavor }}
        #
        # A bare colon matched both, so every ISO BUILD result was filed as a
        # smoke result under a phantom variant literally named "build yellowfin".
        # The 2026-08-24 refresh published it: a "build yellowfin" row reading
        # ✅✅✅✅✅ sat directly above the real yellowfin row reading ❌❌❌❌❌,
        # while the summary line above them said "0 of those pass".
        #
        # That is the worst kind of wrong for this document: the build jobs DO
        # pass, so the phantom row looked like the good news anyone would want to
        # see, on the one axis where there is none. Anchor the exclusion instead.
        smoke = latest_results("installer-smoke.yml", r"^(?!build )[^:]+:")
        tags = overlay_tags()
        installer = image_installer_results_by_cell()
    else:
        # Retained historical inputs carry no full-sweep dates, so
        # FULL_SWEEP_DATES stays empty (unknown) rather than invented.
        luks = inputs["luks"]
        lifecycle = inputs["lifecycle"]
        smoke = inputs["smoke"]
        # Retained inputs predate this axis, and structure needs no results.
        installer = {}
        tags = set()

    # desktop-contract-sweep.yml schedules from the identical build_image /
    # desktops-only set luks-e2e.yml does (both select build_image==true
    # flavors restricted to gnome/kde/cosmic/niri/xfce from build-config.yml)
    # — no separate matrix function needed, lmatrix already is that set.
    contract_raw = contract_results() if inputs is None else inputs["contract"]
    # Translated to the same success/failure vocabulary latest_results()
    # produces, so cell()/desktop_table()/tally() below don't need a second
    # code path — but only for the two outcomes that vocabulary can actually
    # represent. "missing" (no published image), "error" (infra trouble) and
    # "lost" (job died) are none of them a pass OR a demonstrated failure, so
    # they are dropped here rather than forced into one; cell() then reports
    # them as UNTESTED, same as a cell no run has ever touched — which is
    # honest for all three. contract_other below keeps the dropped count
    # visible instead of silently shrinking the denominator.
    contract = {
        k: ("success" if v[0] == "pass" else "failure", v[1], v[2])
        for k, v in contract_raw.items()
        if v[0] in ("pass", "fail")
    }

    luks_key = lambda v, d: f"LUKS {v}:{d}"          # noqa: E731
    smoke_key = lambda v, d: f"{v}:{d}"              # noqa: E731
    contract_key = lambda v, d: f"{v}:{d}"           # noqa: E731

    # Deliberately NO wall-clock timestamp. A generated "as of <now>" line
    # changes on every run, which would (a) make --check always fail and (b)
    # produce a daily commit even when no cell moved. The commit date already
    # records when it ran; what matters here is how fresh the DATA is, which
    # is stated per-axis below and in Provenance.
    #
    # Provenance carries that same "as of <now>" property in disguise, since it
    # names the run behind each verdict and so advances on any re-run. That is
    # why the pull_request gate compares through structural() with provenance
    # masked, rather than byte-for-byte.
    out: list[str] = [
        BEGIN,
        "",
        "*Generated by `scripts/gen-matrix-status.py` — do not edit this block "
        "by hand. It changes only when a cell moves, so the git history of this "
        "file records when each combination flipped.*",
        "",
    ]

    # ── Composite ───────────────────────────────────────────────────────────
    # First, because everything below is an input to it: this is the section
    # that composes the axes into the one claim the word "green" now makes.
    # Collected with per-run coverage above so targeted reruns cannot advance
    # the full-sweep date.
    omissions = omissions_results() if inputs is None else inputs["omissions"]
    parity = parity_results() if inputs is None else inputs["parity"]
    # Retained historical inputs predate digest recording: they bind nothing.
    tested: dict[str, dict] = {}
    if inputs is None:
        baseline_digests = artifact_digests(_baseline_cells()[0])
        tested = {
            "install": results_tested_digests(luks),
            "iso": results_tested_digests(smoke),
            "lifecycle": lifecycle_tested_digests(lifecycle_raw),
            "desktop": baseline_digests,
            "no_silent_omissions": baseline_digests,
            "parity": artifact_digests(_PARITY_CACHE[0] if _PARITY_CACHE else []),
        }
    stage = build_stage_results() if inputs is None else inputs["stage"]
    # The composite reads the build's own Desktop contract verdicts where the
    # sweeps read an older image. The per-axis sections below show the same
    # verdicts: matrix_snapshot.py refuses a board whose headlines disagree
    # with the cells in matrix-provenance.json (#6162).
    composite_contract = dict(contract)
    composite_omissions = dict(omissions)
    composite_parity = dict(parity)
    if inputs is None:
        for moved in bind_build_contract(
            stage, composite_contract, composite_omissions, composite_parity, tested,
        ):
            print(f"note: {moved} scored from its build's Desktop contract job",
                  file=sys.stderr)
    composite_lines, _, _, provenance = composite_section(
        load_green_criteria(),
        stage,
        composite_contract, luks, smoke, lifecycle, composite_omissions,
        composite_parity, install_matrix=lmatrix,
        today=None if inputs is None else inputs["evaluation_date"],
        tested=tested,
        digest_unknown_downgrades_from=load_digest_cutover(),
    )
    installer_headline, installer_lines, installer_records = image_installer_section(
        provenance, desktop_matrix, stage, installer)
    # Next to the composite count, which does not say that a cell installs.
    count = next(i for i, line in enumerate(composite_lines)
                 if line.endswith("published cells are composite-green."))
    composite_lines[count + 2:count + 2] = installer_headline
    out += composite_lines
    out += installer_lines

    contract, omissions, parity = (
        composite_contract, composite_omissions, composite_parity)
    out += omissions_section(desktop_matrix, omissions)
    out += parity_section(desktop_matrix, parity)
    # Scored after the composite, so it cannot move a composite verdict.
    branding_lines, branding = branding_section(provenance, desktop_matrix, stage)
    for cell_key, record in branding.items():
        provenance[cell_key]["branding"] = record
    for cell_key, record in installer_records.items():
        provenance[cell_key]["image_installer"] = record

    # ── LUKS ────────────────────────────────────────────────────────────────
    total, tested, passed = tally(lmatrix, luks, luks_key)
    configured_matrix = _matrix("build_image", desktops_only=False)
    excluded = excluded_tally(
        configured_matrix, lmatrix, luks, luks_key
    )
    undeclared = undeclared_tally(configured_matrix, luks, luks_key)
    out += [
        "## LUKS E2E",
        "",
        f"**{passed} of {total}** cells green "
        f"({tested} tested, {total - tested} never tested).",
        "",
        (
            "The denominator is the amd64 graphical image set that "
            "`luks-e2e.yml` schedules: `build_image` is true, `luks_e2e` is "
            "not false, and the flavor is not a headless base derivative. It "
            "includes image-only variants and overlays such as `gnome-nvidia`, "
            "not only flavors that ship an ISO."
        ),
        "",
    ]
    out += desktop_table(lmatrix, luks, luks_key)
    # Keep historical results visible, but distinguish workflow filtering from
    # cells that were removed from build-config entirely.
    out += [""]
    if excluded:
        out += [
            "Historical results remain for "
            + ", ".join(f"`{c}`" for c in excluded)
            + ". These cells are still declared in "
            + "`.github/build-config.yml` but excluded by current "
            + "`luks-e2e.yml` filters; they are outside the scheduled matrix, "
            + "not current coverage.",
            "",
        ]

    # Named, not just counted, so historical evidence cannot disappear
    # silently when a flavor leaves build-config.
    if undeclared:
        out += [
            "Historical results remain for "
            + ", ".join(f"`{c}`" for c in undeclared)
            + ". `.github/build-config.yml` no longer declares "
            + ("that flavour" if len(undeclared) == 1 else "those flavours")
            + ", so `luks-e2e.yml` cannot schedule "
            + ("it" if len(undeclared) == 1 else "them")
            + " and no run will ever turn "
            + ("it" if len(undeclared) == 1 else "them")
            + " green. "
            + ("It is" if len(undeclared) == 1 else "They are")
            + " outside the current scheduled matrix; a last-measured verdict "
            "is kept visible, not current coverage.",
            "",
        ]

    dates = sorted({v[1] for v in luks.values()})
    if dates:
        out += [
            f"Newest result {dates[-1]}, oldest still-authoritative result "
            f"{dates[0]}. Results older than the most recent round of fixes "
            "are the best available data, not current data.",
            "",
        ]

    # ── Desktop Contract Sweep ──────────────────────────────────────────────
    # tunaOS#858: marlin:kde published with no /usr/share/wayland-sessions/
    # at all — the live payload's desktop detection silently fell back to
    # gnome — and desktop-contract-sweep.yml had been running daily, and
    # catching exactly this class of bug, for two weeks before anyone
    # noticed, because nothing here ever showed its results. Runs directly
    # against the published image (no boot, no DRM render node needed), so
    # it is not subject to the "CI cannot test four of five desktops" gap
    # documented in *Known systemic gaps* below — it is the one axis that
    # gap does not apply to.
    total, tested, passed = tally(desktop_matrix, contract, contract_key)
    out += [
        "## Desktop Contract Sweep",
        "",
        f"**{passed} of {total}** cells satisfy "
        "`build_scripts/checks/verify-desktop-experience.sh` "
        f"({tested} tested, {total - tested} never tested).",
        "",
        (
            "The sweep pulls the **published** `:testing` image and runs the contract "
            "script against it directly (`podman run`, with no boot). It uses "
            "the desktop-only `build_image` denominator. This catches a "
            "desktop whose packages never landed, and it does not depend on "
            "whether hosted CI can boot the image at all."
        ),
        "",
    ]
    out += desktop_table(desktop_matrix, contract, contract_key)
    out += [""]
    # Cells the sweep could not judge and no build's own verdict covers.
    contract_other = sum(
        1 for k, v in contract_raw.items()
        if v[0] not in ("pass", "fail") and k not in contract
    )
    if contract_other:
        out += [
            # This paragraph appears only while the newest sweep holds a
            # non-pass cell.
            f"The most recent sweep left {contract_other} cell(s) outside "
            "the counts above. A cell lands there when it has no published "
            "image, when the registry or the runner fails, or when its job "
            "produces no result. That sweep's own "
            "`desktop-contract-baseline` artifact names them.",
            "",
        ]
    dates = sorted({v[1] for v in contract.values()})
    if dates:
        out += [f"Newest result {dates[-1]}.", ""]

    # ── Bootc Lifecycle ──────────────────────────────────────────────────────
    # `lifecycle` itself was fetched up top, where the composite scores it.
    lifecycle_key = lambda v, d: f"{v}:{d}"            # noqa: E731
    total, tested, passed = tally(desktop_matrix, lifecycle, lifecycle_key)
    out += [
        "## Bootc Lifecycle",
        "",
        f"**{passed} of {total}** cells green "
        f"({tested} tested, {total - tested} never tested).",
        "",
        (
            "Checks image metadata, `bootc install print-configuration`, "
            "and the configured desktop contract. It does not exercise "
            "update, rebase, or rollback transitions."
        ),
        "",
    ]
    out += desktop_table(desktop_matrix, lifecycle, lifecycle_key)
    out += [""]
    dates = sorted({v[1] for v in lifecycle.values()})
    if dates:
        out += [f"Newest result {dates[-1]}.", ""]

    out += branding_lines

    # ── Installer smoke ─────────────────────────────────────────────────────
    total, tested, passed = tally(matrix, smoke, smoke_key)
    pct = round(100 * tested / total) if total else 0
    out += [
        "## Installer smoke",
        "",
        f"**{tested} of {total}** ISO cells have *ever* been "
        f"tested — {pct}% coverage. {passed} of those pass.",
        "",
        "This is the ISO of the older installer path, tested by hand-started "
        "runs of `installer-smoke.yml`. *Image installer* above tests the "
        "installer medium on a schedule. "
        f"For {total - tested} combinations, nobody has confirmed that this "
        "ISO's installer appears on screen.",
        "",
    ]
    out += desktop_table(matrix, smoke, smoke_key)
    out += [
        "",
        # NOT "they need a DRM render node". Run 32681262659 read /dev/dri from
        # inside the guest and found renderD128 present with `[drm] features:
        # -virgl` -- a node without 3D. gnome starts on that same hardware
        # through Mesa's software path. Why the other four do not is open, so
        # this line states the symptom and points at the section that carries
        # the evidence, rather than restating a cause the measurement did not
        # support.
        (
            "cosmic, niri, xfwl4 and kde do not bring a session up on hosted CI. "
            + "Nobody has diagnosed the cause -- gnome starts on the "
            + "same guest, which has a render node but no 3D. See *Known systemic "
            + "gaps*."
        ),
        "",
    ]

    if inputs is not None:
        # The repair input identifies this verbatim historical observation;
        # absent registry inventory is not represented by invented tags.
        out += inputs["overlay_section"].rstrip().splitlines() + [""]
    else:
        # ── Overlays ────────────────────────────────────────────────────────────
        # live-overlay.yml publishes <name>-<tag> of the image the cell
        # publishes as, the tag tacklebox looks up (tunaOS#4497):
        # flounder-sid gnome is flounder-gnome-sid, not flounder-sid-gnome.
        config = tunaos_config.load()
        expected = (
            "-".join(tunaos_config.published_name_tag(config, v, d))
            for v, flavors in matrix.items()
            for d in flavors
            if "nvidia" not in d and "hwe" not in d
        )
        missing = sorted(t for t in expected if t not in tags)
        out += [
            "## Live overlay",
            "",
            f"**{len(tags)}** tags published.",
            "",
        ]
        if missing:
            out += [
                f"Missing for {len(missing)} non-NVIDIA, non-HWE ISO cell(s): "
                + ", ".join(f"`{m}`" for m in missing),
                "",
            ]
        else:
            out += ["Every non-NVIDIA, non-HWE ISO cell has an overlay.", ""]
        import yaml
        out += [receipt_freshness.board_line(receipt_freshness.long_stale(
            config["iso_delivery"]["cutover_targets"],
            yaml.safe_load((CHECKOUT / "image-versions.yaml").read_text())["downloads"],
            CHECKOUT / "iso-qualification/receipts",
            functools.cache(receipt_freshness.pin_landed),
            datetime.datetime.now(datetime.timezone.utc),
        )), ""]

    # ── Provenance ──────────────────────────────────────────────────────────
    # Re-running a cell to the same verdict rewrites this table and nothing
    # else, which is not something a pull request can be answerable for, so
    # VOLATILE_LINE masks these rows out of the structural comparison.
    # Iterated as separate dicts, not merged with `**` — smoke and contract
    # use the identical "variant:desktop" key format (LUKS is alone in
    # prefixing "LUKS "), so a merge would let one silently overwrite the
    # other on every cell they share and undercount both in the table below.
    runs = defaultdict(list)
    for results in (luks, smoke, contract, lifecycle):
        for name, (_, date, run_id) in results.items():
            runs[(date, run_id)].append(name)
    out += [
        "## Provenance",
        "",
        (
            "The run that last asserted each verdict above. A re-run of a cell "
            "moves a row here without moving the cell, so this table refreshes "
            "only when a verdict changes. Treat the dates as \"no older than\"."
        ),
        "",
        "| Date | Run | Cells |",
        "|---|---|---|",
    ]
    for (date, run_id), names in sorted(runs.items(), reverse=True)[:12]:
        url = f"https://github.com/{REPO}/actions/runs/{run_id}"
        out.append(f"| {date} | [{run_id}]({url}) | {len(names)} |")
    out += ["", END]
    return "\n".join(out), provenance


def build(inputs: dict | None = None) -> str:
    """Return the generated document for compatibility with import callers."""
    return build_pair(inputs)[0]


# Lines whose whole content is a readout of live CI or registry state.
VOLATILE_LINE = re.compile(
    r"^(?:"
    r"\| \d{4}-\d\d-\d\d \| \["          # provenance row
    r"|Newest result "                    # freshness of the LUKS data
    r"|Historical results remain for "    # filtered historical LUKS results
    r"|The table above still shows a result for "  # removed cells
    r"|Missing for "                      # depends on published overlay tags
    r"|Every non-NVIDIA, non-HWE ISO cell has an overlay"
    r"|Strict receipts"                   # age of the receipts against the pin
    # Present only while the newest sweep has a cell that neither passed nor
    # failed. One sweep finishing mid-review makes this whole paragraph appear
    # or vanish, which broke the gate on tunaOS#2512 for a line no pull request
    # wrote or can fix. Masking a line cannot hide a line that is absent, so a
    # conditional paragraph has to be named here explicitly.
    r"|The most recent sweep left \d+ cell\(s\) outside "
    # Present only while digest binding withdraws a result; which cells it
    # names moves with every producer run and Promote.
    r"|Digest binding withdrew these results from the composite: "
    # Present only while a Gate reports a branding failure; which cells and
    # check ids it names move with every build run.
    r"|Branding failures: "
    # The same, for the nightly installer run.
    r"|Image installer failures: "
    r")"
)

# Results are live state. NA is structural for scheduled cells; historical
# results can replace NA outside a table's current matrix (see cell()).
LIVE_GLYPH = re.compile(f"[{PASS}{FAIL}{UNTESTED}]")
EVIDENCE_LINK = re.compile(
    rf"\[([{PASS}{FAIL}{UNTESTED}])\]\(https://github\.com/[^)]+#artifacts\)"
)

ROW = re.compile(r"^\| \*\*(?P<variant>[^*]+)\*\* \|")


def table_rows(block: str) -> set[tuple[str, str]]:
    """(section, variant) for every table row in the block.

    Row *existence* is partly live state: variants_in_scope() adds a row for any
    variant a run touched, even one the matrix does not schedule, so gurnard
    appears and vanishes with nothing but the run window moving.
    """
    section, rows = "", set()
    for line in block.splitlines():
        if line.startswith("## "):
            section = line
        match = ROW.match(line)
        if match:
            rows.add((section, match["variant"]))
    return rows


def structural(block: str, keep_rows: set[tuple[str, str]] | None = None) -> str:
    """The part of the generated block a pull request is answerable for.

    The pull_request drift check exists to catch two things, per matrix-status.yml:
    a hand-edit inside the generated block, and a generator that breaks on a
    build-config change. It was instead failing on repo-wide CI churn — a LUKS
    run completing mid-review moves cells, tallies and the provenance table, so
    the gate went red for reasons the PR neither caused nor can fix, and the only
    "fix" available was committing another snapshot that went stale in minutes.

    So compare with live-derived content masked: cell results, every count, the
    data-freshness dates, the provenance rows, the overlay inventory. What
    survives is the shape of the document — its prose, its sections, and which
    cells build-config schedules at all (NA versus scheduled). Historical
    pass/fail results outside that set can appear and expire with the run
    window, so they compare as NA. UNTESTED still means scheduled and is not
    masked to NA. Byte-exact drift is still enforced on the
    scheduled run, which is what actually keeps the file fresh.

    keep_rows limits table rows to those both sides agree exist; pass the
    intersection of table_rows() from each side.
    """
    desktop_matrix = _matrix("build_image", desktops_only=True)
    historical_matrices = {
        "## Silent omissions": desktop_matrix,
        "## Package parity": desktop_matrix,
        "## LUKS E2E": luks_matrix(),
        "## Desktop Contract Sweep": desktop_matrix,
        "## Bootc Lifecycle": desktop_matrix,
        "## Installer smoke": iso_matrix(),
    }
    section, lines = "", []
    for line in block.splitlines():
        if line.startswith("## "):
            section = line
        if VOLATILE_LINE.match(line):
            continue
        match = ROW.match(line)
        if (
            match
            and keep_rows is not None
            and (section, match["variant"]) not in keep_rows
        ):
            continue
        # A green cell links to the run's artifact bundle. Both the glyph and
        # its run URL are live data, so neither belongs in the PR structural
        # drift comparison.
        line = EVIDENCE_LINK.sub(r"\1", line)
        if match and section in historical_matrices:
            scheduled = historical_matrices[section].get(match["variant"], set())
            columns = line.split("|")
            if len(columns) == len(DESKTOPS) + 3:
                for index, desktop in enumerate(DESKTOPS, start=2):
                    if desktop not in scheduled and columns[index].strip() in (PASS, FAIL):
                        columns[index] = f" {NA} "
                line = "|".join(columns)
        line = LIVE_GLYPH.sub("?", line)
        line = re.sub(r"\d+", "N", line)
        if not line.strip() and lines and not lines[-1].strip():
            continue  # dropped lines leave double blanks behind
        lines.append(line)
    return "\n".join(lines)


def structure_only_inputs() -> dict:
    """Empty live evidence, for the pull_request gate that masks all of it.

    `--check-structure` compares the committed block with a fresh one after
    `structural()` has masked every cell result, count, date, provenance row and
    overlay tag. Collecting those from the Actions API first spent 20-35 minutes
    per pull request on runner time (`gh run view --json jobs` answers HTTP 502
    for the largest LUKS runs and is retried with backoff, see
    docs/ci-troubleshooting/ #56) to produce values that were then thrown
    away. What survives the mask is the shape the build configuration gives the
    document, and that does not need a single API call: with no results every
    scheduled cell renders UNTESTED, which the mask reads as the same `?` a
    passing or failing cell becomes.
    """
    return {
        "luks": {},
        "lifecycle": {},
        "smoke": {},
        "contract": {},
        "omissions": {},
        "parity": {},
        "stage": {},
        "evaluation_date": datetime.date.today().isoformat(),
        "overlay_section": "## Live overlay\n\n**0** tags published.\n",
        "context": {},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="exit 1 if the document would change")
    mode.add_argument("--check-structure", action="store_true",
                      help="exit 1 only on differences a pull request controls "
                           "— hand-edits and build-config drift — ignoring "
                           "content derived from live CI state")
    ap.add_argument("--inputs", type=Path,
                    help="render a retained, explicitly dated input snapshot without network access")
    args = ap.parse_args()

    if not DOC.exists():
        sys.exit(f"{DOC} not found — run from the repo root")
    text = DOC.read_text()
    if BEGIN not in text or END not in text:
        sys.exit(f"{DOC} is missing the GENERATED markers")

    head, rest = text.split(BEGIN, 1)
    committed, tail = rest.split(END, 1)
    if args.inputs:
        inputs = load_retained_inputs(args.inputs)
    elif args.check_structure:
        inputs = structure_only_inputs()
    else:
        inputs = None
    generated, provenance = build_pair(inputs)
    # The disclosure sits after the prose's existing blank line, directly
    # above the generated block; stripping it restores that prose exactly.
    head = re.sub(
        r"\n*<!-- BEGIN HISTORICAL SNAPSHOT -->.*?<!-- END HISTORICAL SNAPSHOT -->\n",
        "\n\n", head, flags=re.DOTALL,
    )
    if inputs is not None:
        head += historical_notice(inputs["evaluation_date"]) + "\n"
    updated = head + generated + tail

    if args.check:
        missing_evidence = green_axes_without_evidence(provenance)
        if missing_evidence:
            print(
                "green axes have no evidence URL: " + ", ".join(missing_evidence),
                file=sys.stderr,
            )
            return 1

    if args.check_structure:
        committed = BEGIN + committed + END
        shared = table_rows(committed) & table_rows(generated)
        want = structural(committed, shared)
        got = structural(generated, shared)
        if want == got:
            print("MATRIX-STATUS.md structure is current "
                  "(live CI values deliberately ignored)")
            return 0
        print(
            "docs/MATRIX-STATUS.md differs from the generator in content a pull "
            "request controls: either the generated block was hand-edited, or a "
            "build-config change moved rows the committed doc has not caught up "
            "with. Run scripts/gen-matrix-status.py and commit the result.",
            file=sys.stderr,
        )
        diff = difflib.unified_diff(
            want.splitlines(), got.splitlines(),
            fromfile="committed (live values masked)",
            tofile="generated (live values masked)",
            lineterm="",
        )
        print("\n".join(diff), file=sys.stderr)
        return 1

    if not args.check:
        # The JSON is regenerated whenever the doc is, and also when the
        # doc happens to be byte-identical: same inputs, same payload, so
        # this is idempotent rather than churn.
        payload = {"about": "Which run asserted which criterion, when — "
                      "per published cell, per axis. Generated by "
                      "scripts/gen-matrix-status.py alongside "
                      "MATRIX-STATUS.md; evidence links to the asserting "
                      "run's retained artifact bundle; empty run+date means "
                      "the axis has no current assertion for that cell. "
                      "Optional tested_digest/promoted_digest ({arch: "
                      "digest}) and digest_status bind a result to the "
                      "image it tested; downgrade_reason (digest-mismatch "
                      "or digest-unknown) means the result does not count "
                      "toward composite green.",
             "summary": (
                 factory_health_summary(provenance, generated) if provenance else {}
             ),
             "cells": provenance}
        payload["snapshot_context"] = inputs["context"] if inputs is not None else {
            "kind": "live-collection",
            "configuration_sha256": {name: configuration_digest(name) for name in CONFIGURATION_FILES},
        }
        payload["snapshot"] = snapshot_identity(updated, payload)
        PROV.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    if updated == text:
        print("MATRIX-STATUS.md already current")
        return 0
    if args.check:
        print("MATRIX-STATUS.md is out of date", file=sys.stderr)
        return 1
    DOC.write_text(updated)
    print(f"MATRIX-STATUS.md regenerated ({os.path.getsize(DOC)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
