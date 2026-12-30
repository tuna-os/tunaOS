"""tunaOS#6107: an ISO with an offline store needs its layer-verify line read.

The tacklebox pin moved to a commit that reads every offline payload layer back
before packing (PR #6157), but no CI step read the build log, so the check was
inferred and never observed. These tests hold that the ISO E2E job keeps the
build log, fails a store-carrying ISO whose log lacks the verify line, and
uploads the log.

Falsification: behavioural for the gate script and the evidence staging (both
run for real; only xorriso is faked). Structural for the workflow: remove the
`tee` or the gate call from the build step, or the log from the upload list,
and the workflow tests go red.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "check-offline-store-verify.sh"
STAGE = ROOT / "scripts" / "stage-iso-e2e-evidence.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "iso-e2e.yml"

VERIFY = "[offline-store] verifying layers of ghcr.io/tuna-os/albacore:gnome"
STORE = "'/LiveOS/store.squashfs.img'"


def run_gate(tmp_path: Path, log: str, listing: str, xorriso_rc: int = 0):
    fake = tmp_path / "bin" / "xorriso"
    fake.parent.mkdir()
    fake.write_text(
        f'#!/usr/bin/env bash\nprintf "%s\\n" "{listing}"\nexit {xorriso_rc}\n'
    )
    fake.chmod(0o755)
    log_file = tmp_path / "iso-build.log"
    log_file.write_text(log)
    return subprocess.run(
        ["bash", str(GATE), str(tmp_path / "x.iso"), str(log_file)],
        env={**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )


def lines(result, prefix: str) -> list[str]:
    return [x for x in result.stdout.splitlines() if x.startswith(prefix)]


def test_a_store_without_the_verify_line_fails(tmp_path):
    result = run_gate(tmp_path, "building\n", STORE)
    assert result.returncode != 0
    assert lines(result, "::error::")


def test_the_matched_verify_line_is_surfaced(tmp_path):
    result = run_gate(tmp_path, f"building\n{VERIFY}\n", STORE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(VERIFY in x for x in lines(result, "::notice::"))


def test_an_iso_without_a_store_passes_with_a_notice(tmp_path):
    result = run_gate(tmp_path, "building\n", "")
    assert result.returncode == 0, result.stdout + result.stderr
    assert lines(result, "::notice::")


def test_an_unreadable_iso_does_not_pass_as_storeless(tmp_path):
    result = run_gate(tmp_path, f"{VERIFY}\n", "", xorriso_rc=5)
    assert result.returncode != 0


@pytest.mark.parametrize(
    "label",
    ["squashfs carries SELinux labels", "selinux-pseudo failed", "mksquashfs -pf rejected"],
)
def test_labelling_lines_are_surfaced_and_never_fail(tmp_path, label):
    result = run_gate(tmp_path, f"{VERIFY}\nwarning: {label}\n", STORE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(label in x for x in lines(result, "::notice::"))


def test_no_labelling_line_is_reported_and_does_not_fail(tmp_path):
    result = run_gate(tmp_path, f"{VERIFY}\n", STORE)
    assert result.returncode == 0
    assert len(lines(result, "::notice::")) == 2


def test_the_build_log_survives_evidence_staging(tmp_path):
    src = tmp_path / "out"
    src.mkdir()
    (src / "iso-build.log").write_text(VERIFY)
    subprocess.run(["bash", str(STAGE), str(src), str(tmp_path / "stage")], check=True)
    assert (tmp_path / "stage" / "iso-build.log").read_text() == VERIFY


def steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["e2e"]["steps"]


def test_the_build_step_tees_the_iso_log_and_gates_on_it():
    run = next(s["run"] for s in steps() if s.get("name") == "Build the ISO on this runner")
    assert "set -euo pipefail" in run
    # Join shell line continuations after a pipe.
    run = re.sub(r"\|\s*\n\s*", "| ", run)
    build = next(x for x in run.splitlines() if " just iso " in x)
    assert "2>&1 | tee iso-e2e-out/iso-build.log" in build
    assert run.index(build) < run.index("check-offline-store-verify.sh")


def test_the_build_log_is_uploaded():
    upload = next(s for s in steps() if s.get("name") == "Upload artifacts")
    assert "iso-e2e-stage/iso-build.log" in upload["with"]["path"].split()


# tunaOS#6166: the matched lines are kept on their own, so that reading them
# needs only the artifact, and "no such line" differs from "capture not run".
CAPTURE = "Keep the SELinux build lines"


def run_capture(tmp_path: Path, log: str | None) -> tuple[str, str]:
    step = next(s for s in steps() if s.get("name") == CAPTURE)
    if log is not None:
        (tmp_path / "iso-e2e-out").mkdir()
        (tmp_path / "iso-e2e-out" / "iso-build.log").write_text(log)
    summary = tmp_path / "summary.md"
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_STEP_SUMMARY": str(summary)},
        check=True,
    )
    kept = (tmp_path / "iso-e2e-stage" / "iso-build-selinux.log").read_text()
    return kept, summary.read_text()


@pytest.mark.parametrize(
    "line",
    [
        VERIFY,
        "squashfs carries SELinux labels",
        "selinux-pseudo failed",
        "mksquashfs -pf rejected",
        "SELinux policy not found",
        "linux /vmlinuz enforcing=0",
    ],
)
def test_selinux_build_lines_are_kept_and_summarised(tmp_path, line):
    kept, summary = run_capture(tmp_path, f"unrelated\n{line}\n")
    assert line in kept
    assert line in summary
    assert "unrelated" not in kept


def test_a_noisy_log_is_bounded_and_keeps_the_named_lines(tmp_path):
    noise = "SELinux noise\n" * 5000
    kept, _ = run_capture(tmp_path, f"{noise}selinux-pseudo failed\n")
    assert "selinux-pseudo failed" in kept
    assert len(kept.splitlines()) < 500


@pytest.mark.parametrize("log", [None, "unrelated\n"])
def test_an_absent_line_is_stated(tmp_path, log):
    kept, _ = run_capture(tmp_path, log)
    assert ("build log not found" if log is None else "no match") in kept


def test_the_kept_lines_are_uploaded_after_staging():
    names = [s.get("name") for s in steps()]
    assert (
        names.index("Stage readiness evidence")
        < names.index(CAPTURE)
        < names.index("Upload artifacts")
    )
    step = steps()[names.index(CAPTURE)]
    assert step["if"] == "always()"
    assert step["continue-on-error"] is True
    upload = steps()[names.index("Upload artifacts")]
    assert "iso-e2e-stage/iso-build-selinux.log" in upload["with"]["path"].split()
