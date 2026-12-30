"""A failed image build must say why at the end of its job log (#2518).

Run 52650175523 (albacore:gnome-nvidia-hwe) failed in `Build Image`, and the
run report showed only post-build output, so the cause was unknown.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/reusable-build-image.yml"
TITLE = "::error title=Image build failed::"


def steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["build_push"]["steps"]


def run_step(script: str, cwd: Path, **env: str) -> subprocess.CompletedProcess:
    # The flags GitHub uses for `shell: bash`.
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        check=False,
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


def excerpt(tmp_path: Path, log: str | None) -> subprocess.CompletedProcess:
    if log is not None:
        (tmp_path / "build-image.log").write_text(log)
    return run_step(steps()[-1]["run"], tmp_path, RUNNER_TEMP=str(tmp_path))


def annotation(result: subprocess.CompletedProcess) -> str:
    lines = [ln for ln in result.stdout.splitlines() if ln.startswith(TITLE)]
    assert len(lines) == 1, result.stdout
    return lines[0].removeprefix(TITLE)


def test_the_excerpt_is_the_last_step_and_runs_only_on_a_failed_build():
    step = steps()[-1]
    assert step["if"] == "failure() && steps.build-image.outcome == 'failure'"
    assert step["shell"] == "bash"


def test_an_early_error_reaches_the_annotation_and_trace_lines_do_not(tmp_path):
    log = "\n".join(
        ["+ echo ERROR-from-trace", "Problem: nothing provides kmod at 100%"]
        + [f"cleanup line {i}" for i in range(500)]
        + ["++ false", "the last line"]
    )
    result = excerpt(tmp_path, log + "\n")
    assert result.returncode == 0, result.stderr
    message = annotation(result)
    assert "Problem: nothing provides kmod at 100%25%0A" in message
    assert "the last line" in message
    assert "ERROR-from-trace" not in result.stdout
    assert "++ false" not in result.stdout


def test_the_annotation_stays_short_and_keeps_both_parts(tmp_path):
    log = "".join(f"error: number {i} {'x' * 400}\n" for i in range(200))
    result = excerpt(tmp_path, log + "final words\n")
    assert result.returncode == 0, result.stderr
    message = annotation(result)
    assert len(message) <= 4200
    assert "error: number 199" in message
    assert "final words" in message


@pytest.mark.parametrize("log", [None, "", "+ only a trace\n", "all fine\n"])
def test_a_missing_or_unmatched_log_does_not_fail_the_step(tmp_path, log):
    result = excerpt(tmp_path, log)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("build_rc,step_rc", [(0, 0), (3, 3), (124, 1), (137, 1)])
def test_tee_keeps_the_build_exit_status(tmp_path, build_rc, step_rc):
    build = next(s for s in steps() if s.get("id") == "build-image")
    (tmp_path / "scripts").mkdir()
    base = tmp_path / "scripts/get-base-image.sh"
    base.write_text("#!/bin/sh\necho base\n")
    base.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in {
        "sudo": f"echo build-stdout; echo build-stderr >&2; exit {build_rc}",
        "just": "exit 0",
    }.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)

    result = run_step(
        build["run"],
        tmp_path,
        PATH=f"{bin_dir}:{os.environ['PATH']}",
        RUNNER_TEMP=str(tmp_path),
        GITHUB_ENV=str(tmp_path / "github_env"),
        IMAGE_VARIANT="albacore",
        FLAVOR="gnome",
        DEFAULT_TAG="gnome",
        PLATFORM="linux/amd64",
        CHAIN_BASE_IMAGE="chain",
        BUILD_BOUND_MINUTES="1",
    )
    assert result.returncode == step_rc, result.stdout + result.stderr
    log = (tmp_path / "build-image.log").read_text()
    assert "build-stdout" in log and "build-stderr" in log
