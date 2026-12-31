"""A deterministic red image build is never rerun (#5894, tuna-os/ci#33).

rerun-infra-failures.yml is the only path that may rerun a failed job, and it
reruns only failures it can attribute to infra. Live Overlay Artifacts
dispatches are per-cell fan-out on one main SHA, so each run names its cell and
base digest for the rerun audit.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
CLASSIFIER = WORKFLOWS / "rerun-infra-failures.yml"
RERUN_CALL = re.compile(r"gh run rerun|/rerun(?![-\w])|rerun-failed-jobs|reRunWorkflow|reRunJob")


def test_only_the_classifier_reruns_jobs():
    paths = [*WORKFLOWS.glob("*.y*ml"), *(ROOT / ".github/actions").rglob("*.y*ml")]
    paths += [*(ROOT / ".github/scripts").glob("*"), *(ROOT / "scripts").rglob("*.*")]
    offenders = []
    for path in paths:
        if path == CLASSIFIER or path.suffix not in {".yml", ".yaml", ".sh", ".py"}:
            continue
        code = (line for line in path.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith("#"))
        if any(RERUN_CALL.search(line) for line in code):
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, f"rerun through {CLASSIFIER.name} instead: {offenders}"


def classify(tmp_path: Path, log_fetch: str) -> str:
    """Run the classify step against a stub gh with one failed job."""
    steps = yaml.safe_load(CLASSIFIER.read_text(encoding="utf-8"))["jobs"]["classify-and-rerun"]["steps"]
    script = next(s["run"] for s in steps if s.get("id") == "classify")
    gh = tmp_path / "gh"
    gh.write_text(f'#!/bin/bash\nif [[ "$*" == *"/logs"* ]]; then\n{log_fetch}\nfi\necho 1\n')
    gh.chmod(0o755)
    output = tmp_path / "output"
    env = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "REPO": "o/r",
        "RUN_ID": "1",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    subprocess.run(["bash", "-c", script], env=env, check=True)
    return re.search(r"^infra=(\w+)$", output.read_text(), re.MULTILINE).group(1)


@pytest.mark.parametrize(
    ("log_fetch", "infra"),
    [
        ('echo "error: package not found"; exit 0', "false"),
        ('echo "The runner has received a shutdown signal"; exit 0', "true"),
        # A dead runner uploads no log.
        ('echo "gh: Not Found (HTTP 404)" >&2; exit 1', "true"),
        # An unread log says nothing about the failure.
        ('echo "gh: API rate limit exceeded (HTTP 403)" >&2; exit 1', "false"),
        ('echo "gh: Server Error (HTTP 500)" >&2; exit 1', "false"),
    ],
)
def test_only_an_attributed_failure_is_infra(tmp_path, log_fetch, infra):
    assert classify(tmp_path, log_fetch) == infra


def test_a_live_overlay_run_names_its_cell_and_base():
    doc = yaml.safe_load((WORKFLOWS / "live-overlay.yml").read_text(encoding="utf-8"))
    run_name = doc.get("run-name", "")
    for name in ("inputs.variant", "inputs.flavors", "inputs.base_index_digest"):
        assert name in run_name
