"""tunaOS#5858: the sweep that gates :stable promotion graded :stable itself.

desktop-contract-sweep.yml resolved each cell to the bare tag, which under
RFC 018 is the :stable ring. scripts/promote-stable.py holds a newer :testing
image until that sweep result passes, so a failing stable image blocked its own
replacement: run 51613263595 failed six GNOME cells on the terminal font check
after the fix (#6021) was on main.

Falsification: behavioural. The test runs the sweep step's own ref line with
the real resolver and config; reading the bare tag again yields a ref without
-testing.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SWEEP = ROOT / ".github/workflows/desktop-contract-sweep.yml"


def _ref_line() -> str:
    steps = yaml.safe_load(SWEEP.read_text())["jobs"]["sweep"]["steps"]
    run = next(s for s in steps if s.get("id") == "check")["run"]
    lines = re.findall(r"^\s*(REF=.*)$", run, re.M)
    assert len(lines) == 1, lines
    return lines[0]


@pytest.mark.parametrize(
    ("variant", "desktop", "image"),
    [
        ("yellowfin", "gnome", "yellowfin:gnome-testing"),
        # Suffixed variant: the ring goes after the suffix.
        ("flounder-sid", "gnome", "flounder:gnome-sid-testing"),
    ],
)
def test_the_sweep_reads_the_ring_that_supplies_candidates(variant, desktop, image):
    done = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'{_ref_line()}\nprintf %s "$REF"'],
        cwd=ROOT, text=True, capture_output=True, check=True,
        env={**os.environ, "VARIANT": variant, "DESKTOP": desktop,
             "GITHUB_REPOSITORY_OWNER": "tuna-os"},
    )
    assert done.stdout.endswith(f"/{image}"), done.stdout
