"""tunaOS#6243: the ISO E2E reads tacklebox's SELinux labelling result lines.

Since tacklebox#628 the build log carries the squash script's result lines. The
gate and the capture step did not match two of them. With --verbose the log
also holds the script's source, whose `echo` commands quote every one of these
messages (notices of run 52343180343), so a source line must not be read as a
result.

Falsification: behavioural; the gate and the step's script both run. Drop a
pattern, or the source-line filter, and the matching test goes red.
"""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

_E2E = runpy.run_path(
    str(Path(__file__).with_name("test_issue_6107_iso_e2e_reads_the_offline_store_verify_line.py"))
)
run_gate, run_capture, VERIFY, STORE = (
    _E2E[k] for k in ("run_gate", "run_capture", "VERIFY", "STORE")
)

RESULTS = [
    ">>> [live] no SELinux labels for this squashfs",
    ">>> [live] selinux pseudo file: 204766 lines",
    ">>> [live] combined selinux pseudo file: 204766 lines",
]

# From internal/install/live.go at 2f57899, as --verbose prints it.
SOURCE = """\
tacklebox selinux-pseudo "$MOUNT" "$PF" || { echo "::warning title=selinux-pseudo failed::x" >>"$PF.report"; }
  echo ">>> [live] selinux pseudo file: $N lines" >>"$PF.report"
    echo "::warning title=mksquashfs -pf rejected the SELinux pseudo file::$VER" >>"$PF.report"
  echo ">>> [live] no SELinux labels for this squashfs" >>"$PF.report"
"""


@pytest.mark.parametrize("line", RESULTS)
def test_the_gate_surfaces_the_result_line(tmp_path, line):
    result = run_gate(tmp_path, f"{VERIFY}\n{line}\n", STORE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"::notice::{line}" in result.stdout.splitlines()


@pytest.mark.parametrize("line", RESULTS)
def test_the_capture_step_names_the_result_line(tmp_path, line):
    # Enough other SELinux lines to push an unnamed line past the bound.
    kept, _ = run_capture(tmp_path, "SELinux noise\n" * 500 + f"{line}\n")
    assert line in kept


def test_the_gate_does_not_read_script_source_as_a_result(tmp_path):
    result = run_gate(tmp_path, f"{VERIFY}\n{SOURCE}\n", STORE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "$PF" not in result.stdout
    assert "no SELinux labelling line" in result.stdout


def test_the_capture_step_drops_script_source(tmp_path):
    kept, _ = run_capture(tmp_path, f"{SOURCE}\n")
    assert "$PF" not in kept
    assert "no match" in kept
