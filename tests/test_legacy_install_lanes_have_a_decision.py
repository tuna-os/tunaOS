"""Every CI lane that builds and tests the live ISO has a recorded decision (tunaOS#5966).

The table in installer-medium/docs/retire-path.md is what a maintainer reads
before deleting a workflow, so a lane without a row loses its coverage unseen.
The lanes are derived from the workflows.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
DOC = ROOT / "installer-medium" / "docs" / "retire-path.md"

BUILDS_ISO = re.compile(r"\bjust iso |scripts/build-iso-tacklebox\.sh ")
# Builds an ISO only to harvest its initramfs, then discards it: no test.
NOT_A_TEST = {"live-initramfs.yml"}
# Called by another lane's job, so it builds no ISO itself.
CALLS = re.compile(r"uses: \S*/luks-e2e\.yml")


def iso_lanes() -> set[str]:
    lanes = set()
    for path in WORKFLOWS.glob("*.yml"):
        code = "\n".join(
            line for line in path.read_text().splitlines()
            if not line.lstrip().startswith(("#", "- 'scripts/", "- '!scripts/"))
        )
        if BUILDS_ISO.search(code) or CALLS.search(code):
            lanes.add(path.name)
    return lanes - NOT_A_TEST


def rows() -> set[str]:
    section = DOC.read_text().split("## Legacy install lanes in CI\n", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"^\| `([\w.-]+\.yml)` \|", section, re.MULTILINE))


def test_each_iso_lane_has_one_row():
    assert rows() == iso_lanes()
