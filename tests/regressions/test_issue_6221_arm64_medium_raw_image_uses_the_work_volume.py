"""#6221: the arm64 medium build keeps its raw image on the prepared work volume.

build-medium.sh writes a large raw disk image under ${MEDIUM_WORK:-$TMPDIR/...}.
Passing only the output path ($WORK/medium.iso) puts the final ISO on /mnt but
leaves the raw image on the root filesystem of the runner. The build step must
set MEDIUM_WORK to the work volume and carry it through sudo, which resets the
environment.

Falsification: behavioural — the "Build the medium" step of the arm64-medium job
is cut out of the workflow text; the unfixed step has no MEDIUM_WORK and fails.
"""

from __future__ import annotations

import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/image-installer.yml"


def build_step() -> str:
    text = WORKFLOW.read_text()
    job = re.search(r"^  arm64-medium:\n(.*?)(?=^  \S)", text, re.S | re.M)
    assert job, "no arm64-medium job"
    step = re.search(
        r"^      - name: Build the medium\n(.*?)(?=^      - name: |\Z)", job.group(1), re.S | re.M
    )
    assert step, "no Build the medium step in arm64-medium"
    return step.group(1)


def test_build_step_pins_medium_work_to_the_work_volume():
    run = build_step()
    # sudo resets the environment, so the variable has to be on the sudo line.
    assert re.search(r'MEDIUM_WORK="?\$\{?WORK\}?"?', run), run
    assert re.search(r"sudo\s+(--preserve-env=\S*MEDIUM_WORK\S*|env\s+MEDIUM_WORK=)", run), (
        "MEDIUM_WORK must survive sudo: " + run
    )
