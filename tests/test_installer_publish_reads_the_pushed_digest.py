"""image-installer.yml takes the published digest from the push, not from skopeo inspect.

The installer image is an OCI artifact with the config type
application/vnd.tunaos.installer.config.v1+json. ``skopeo inspect --format``
reads an image config, so it refused the artifact right after the push and the
first publish failed (brussels run 47712464094, "unsupported image-specific
operation on artifact"). ``skopeo copy --digestfile`` records the digest of the
manifest it wrote, with no image config read.

Falsification: behavioural -- run the publish step's push-and-compare lines
with a fake skopeo that refuses ``inspect`` on the artifact, as the real one
does; restore the inspect line and the step fails.
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/image-installer.yml"
DIGEST = "sha256:" + "c" * 64


def publish_run() -> str:
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    for job in jobs.values():
        for step in job.get("steps", []):
            if step.get("name") == "Publish the installer image by digest":
                return step["run"]
    raise AssertionError("no Publish the installer image by digest step")


def push_and_compare(run: str) -> str:
    lines = run.splitlines()
    start = next(i for i, line in enumerate(lines) if line.lstrip().startswith("skopeo copy --all"))
    end = next(i for i, line in enumerate(lines) if "registry digest" in line)
    return "\n".join(lines[start : end + 1])


def test_the_publish_step_does_not_inspect_the_pushed_artifact():
    run = publish_run()
    assert 'skopeo inspect --format' not in run.split("cosign_retry")[0]
    assert "--digestfile" in run


def test_the_push_and_compare_pass_against_a_skopeo_that_refuses_inspect(tmp_path: Path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "skopeo"
    fake.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            if [[ "$1" == inspect ]]; then
              echo 'unsupported image-specific operation on artifact' >&2
              exit 1
            fi
            for ((i = 1; i <= $#; i++)); do
              if [[ "${{!i}}" == --digestfile ]]; then
                j=$((i + 1)); printf '%s' '{DIGEST}' > "${{!j}}"
              fi
            done
            """
        )
    )
    fake.chmod(0o755)
    script = "set -euo pipefail\n" f'manifest="{DIGEST}"\n' + push_and_compare(publish_run()) + '\necho "ok $digest"\n'
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", WORK=str(tmp_path), ref="ghcr.io/x/y:t")
    result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"ok {DIGEST}"
