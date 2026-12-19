"""image-installer.yml logs cosign in to GHCR before it signs the installer image.

skopeo and cosign keep separate registry logins. The publish step logged in
with skopeo only, so the push succeeded and cosign then failed to upload the
signature: "UNAUTHORIZED: unauthenticated: User cannot be authenticated with
the token provided" (brussels run 47724097742).

Falsification: behavioural -- run the publish step's lines from sourcing
cosign-retry.sh through the sign call with a fake cosign that refuses to sign
before a login; remove the login line and the step fails.
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"


def publish_run() -> str:
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    for job in jobs.values():
        for step in job.get("steps", []):
            if step.get("name") == "Publish the installer image by digest":
                return step["run"]
    raise AssertionError("no Publish the installer image by digest step")


def source_through_sign(run: str) -> str:
    lines = run.splitlines()
    start = next(i for i, line in enumerate(lines) if "cosign-retry.sh" in line)
    end = next(i for i, line in enumerate(lines) if "cosign sign" in line)
    return "\n".join(lines[start : end + 1])


def test_cosign_logs_in_to_ghcr_before_it_signs(tmp_path: Path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    marker = tmp_path / "logged-in"
    fake = bindir / "cosign"
    fake.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            if [[ "$1" == login ]]; then
              [[ "$2" == ghcr.io ]] || exit 2
              [[ "$(cat)" == token ]] || exit 3
              touch '{marker}'
              exit 0
            fi
            if [[ "$1" == sign ]]; then
              [[ -e '{marker}' ]] && exit 0
              echo 'UNAUTHORIZED: unauthenticated: User cannot be authenticated with the token provided.' >&2
              exit 1
            fi
            exit 4
            """
        )
    )
    fake.chmod(0o755)
    script = "set -euo pipefail\n" + source_through_sign(publish_run()) + "\necho signed\n"
    env = dict(
        os.environ,
        PATH=f"{bindir}:{os.environ['PATH']}",
        GITHUB_WORKSPACE=str(ROOT),
        GITHUB_ACTOR="tuna-bot",
        GH_TOKEN="token",
        WORKFLOW_REF="tuna-os/tunaOS/.github/workflows/image-installer.yml@main",
        dest="ghcr.io/tuna-os/x-installer",
        digest="sha256:" + "d" * 64,
        SIGN_DEADLINE_MINUTES="1",
    )
    result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("signed")
