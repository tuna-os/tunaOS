"""The heavy builds run on merge-queue entries, chosen by each workflow's own
pull_request `paths` (.github/scripts/queue-relevant.py)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def relevant(workflow: str, *paths: str) -> str:
    return subprocess.run(
        [sys.executable, str(ROOT / ".github/scripts/queue-relevant.py"), str(WORKFLOWS / workflow)],
        input="".join(p + "\n" for p in paths), text=True, capture_output=True, check=True,
    ).stdout.strip()


@pytest.mark.parametrize("workflow, path, expected", [
    ("build-icefish.yml", "icefish/ci/publish.sh", "true"),
    ("build-icefish.yml", "flake.lock", "true"),
    ("build-snapper.yml", "snapper/ci.sh", "true"),
    ("build-snapper.yml", "installer-medium/frontends/tuna/x", "true"),
    ("tuna-pr-images.yml", "scripts/config.py", "true"),
    # A later `!` pattern takes the path back.
    ("tuna-pr-images.yml", "scripts/iso_builder.py", "false"),
    # Its `*` stops at a slash.
    ("tuna-pr-images.yml", "scripts/iso_x/y.py", "true"),
    ("tuna-pr-images.yml", "README.md", "false"),
])
def test_a_queue_entry_builds_what_a_pull_request_path_filter_selects(workflow, path, expected):
    assert relevant(workflow, path) == expected
    assert relevant(workflow, "docs/x.md", path) == expected


def test_no_publish_credential_or_secret_reaches_the_queue():
    doc = yaml.safe_load((WORKFLOWS / "merge-queue-builds.yml").read_text())
    assert not [name for name, job in doc["jobs"].items() if "secrets" in job]
    niri = yaml.safe_load((WORKFLOWS / "build-icefish.yml").read_text())["jobs"]["niri-gpu"]
    assert "github.event_name != 'merge_group'" in niri["if"]


HEAD_REF = "refs/heads/gh-readonly-queue/main/pr-7-0123abc"


def trusted(*entries, head_ref=HEAD_REF):
    nodes = [{"position": i, "pullRequest": {"number": n, "isCrossRepository": fork}}
             for i, (n, fork) in enumerate(entries, 1)]
    answer = {"data": {"repository": {"mergeQueue": {"entries": {"nodes": nodes}}}}}
    return subprocess.run(
        [sys.executable, str(ROOT / ".github/scripts/queue-trusted.py"), head_ref],
        input=json.dumps(answer), text=True, capture_output=True,
    ).stdout.strip()


@pytest.mark.parametrize("entries, expected", [
    ([(7, False)], "true"),
    ([(5, False), (7, False), (9, True)], "true"),  # a fork behind is not in it
    ([(7, True)], "false"),
    ([(5, True), (7, False)], "false"),  # stacked on a fork
    ([(5, False)], "false"),  # the entry is not in the answer
])
def test_fork_code_in_or_ahead_of_the_entry_is_not_trusted(entries, expected):
    assert trusted(*entries) == expected


def test_an_unreadable_queue_is_not_trusted():
    assert trusted((7, False), head_ref="refs/heads/other") != "true"


def test_the_builds_need_a_trusted_entry_and_snapper_does_not_gate():
    jobs = yaml.safe_load((WORKFLOWS / "merge-queue-builds.yml").read_text())["jobs"]
    for name in ("icefish", "snapper", "tuna"):
        assert "needs.changes.outputs.trusted == 'true'" in jobs[name]["if"], name
    assert "snapper" not in jobs["gate"]["needs"]


@pytest.mark.parametrize("workflow, job", [
    ("build-icefish.yml", "changed"),
    ("build-icefish.yml", "build"),
    ("build-icefish.yml", "update-signature"),
    ("build-snapper.yml", "gate"),
    ("tuna-pr-images.yml", "tuna_build_inputs"),
])
def test_a_fork_pull_request_still_builds(workflow, job):
    condition = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"][job]["if"]
    assert "github.event.pull_request.head.repo.full_name != github.repository" in condition
