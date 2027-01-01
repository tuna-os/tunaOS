"""Every Snapper step that can download from GitHub releases has a token.

Upstream build.sh (canonical/ubuntu-core-desktop) downloads the snaps that
`ci.sh fetch` did not get. Without GH_TOKEN the request counts against the
shared runner address and fails with HTTP 403 (run 53152988471).
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
JOBS = yaml.safe_load((ROOT / ".github/workflows/build-snapper.yml").read_text())["jobs"]


@pytest.mark.parametrize("job", ["gate", "publish"])
def test_download_steps_have_a_token(job):
    steps = [
        s
        for s in JOBS[job]["steps"]
        if any(f"snapper/ci.sh {stage}" in s.get("run", "") for stage in ("fetch", "build"))
    ]
    assert len(steps) >= 3, "the fetch, gate build and release build steps"
    for step in steps:
        env = {**JOBS[job].get("env", {}), **step.get("env", {})}
        assert env.get("GH_TOKEN") == "${{ github.token }}", step["name"]
