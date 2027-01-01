"""The heavy builds run on merge-queue entries, chosen by each workflow's own
pull_request `paths` (.github/scripts/queue-relevant.py)."""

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
    # `*` stops at a slash.
    ("build-snapper.yml", "installer-medium/frontends/tuna/x", "false"),
    ("tuna-pr-images.yml", "scripts/config.py", "true"),
    # A later `!` pattern takes the path back.
    ("tuna-pr-images.yml", "scripts/iso_builder.py", "false"),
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
