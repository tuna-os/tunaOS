"""The Aurora closure check must cover the pins that the image build installs.

The check itself needs dnf5, so scripts/aurora/test-repository-closure.sh tests
it in a Fedora container in aurora-trial.yml. Here: the wrapper reads the real
build script, and the workflow runs both.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = "build_scripts/asahi/install-aurora-stack.sh"


def test_the_pinned_check_takes_release_and_allowlist_from_the_build_script(tmp_path):
    for name in (INSTALLER, "scripts/aurora/check-pinned-release.sh"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    log = tmp_path / "calls.log"
    (tmp_path / "scripts/aurora/check-repository-closure.sh").write_text(f'echo "check $2" >>"{log}"\n')
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("curl", "sha256sum", "tar"):
        (bindir / tool).write_text(f'#!/bin/bash\necho "{tool} $*" >>"{log}"\ncat >/dev/null </dev/null\n')
        (bindir / tool).chmod(0o755)

    result = subprocess.run(
        ["bash", str(tmp_path / "scripts/aurora/check-pinned-release.sh")],
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
        capture_output=True, text=True, check=False, timeout=60,
    )

    assert result.returncode == 0, result.stderr
    source = (ROOT / INSTALLER).read_text()
    release = re.search(r"^AURORA_RELEASE=(\S+)$", source, re.M).group(1)
    block = re.search(r"^ALLOWED=\(\n(.*?)^\)", source, re.M | re.S).group(1)
    allowed = [word for line in block.splitlines() if not line.lstrip().startswith("#") for word in line.split()]
    assert "kernel-aurora" in allowed
    calls = log.read_text()
    assert f"/releases/download/{release}/repository-metadata-{release}.tar.gz" in calls
    assert f"check {','.join(allowed)}\n" in calls


def test_the_trial_job_runs_the_red_cases_and_the_pinned_release():
    doc = yaml.safe_load((ROOT / ".github/workflows/aurora-trial.yml").read_text())
    runs = "\n".join(step.get("run", "") for step in doc["jobs"]["trial"]["steps"])
    assert runs.index("test-repository-closure.sh") < runs.index("check-pinned-release.sh")
