"""tunaOS#6533: the AWS runner of `Resolve cells` must have enough memory.

The job ran on the shared tuna-os/ci pool `small-amd64`, which named no RAM
minimum. RunsOn gave it a t3.nano with 412 MiB; the runner hook was killed
with exit 137 and no cell was tested (run 52868262467). This repository now
defines the pool, because a repository pool replaces the shared one.

Falsification: structural. Remove `small-amd64` from .github/runs-on.yml, or
its `ram` key, and this test fails.
"""
from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_every_small_amd64_job_gets_at_least_4_gb():
    workflows = (ROOT / ".github" / "workflows").glob("*.y*ml")
    assert any("runner=small-amd64" in w.read_text() for w in workflows)
    pool = yaml.safe_load((ROOT / ".github" / "runs-on.yml").read_text())["runners"]["small-amd64"]
    ram = pool["ram"]
    assert min(ram if isinstance(ram, list) else [ram]) >= 4
    assert not any(str(f).startswith("t") for f in pool["family"])
