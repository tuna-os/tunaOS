"""tunaOS#6533: `Resolve cells` must take its AWS pool from tuna-os/ci.

The shared pool `small-amd64` named no RAM minimum, RunsOn gave the job a
t3.nano with 412 MiB, and the runner hook was killed with exit 137 (run
52868262467). tuna-os/ci#246 set the minimum, and tests it there. A pool of
the same name in this repository replaces the shared one as a whole, so it
could drop that minimum and the org's Spot-only rule.

Falsification: structural. Add `small-amd64` to .github/runs-on.yml and this
test fails.
"""
from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_no_local_pool_replaces_the_shared_small_amd64():
    cfg = yaml.safe_load((ROOT / ".github" / "runs-on.yml").read_text())
    assert cfg["runners"]
    assert "small-amd64" not in cfg["runners"]
