"""A failed dnf transaction must name its cause in a GitHub annotation.

Issue #5691: Yellowfin niri failed on every scheduled run while the job
summary showed only "exit 1"; the cause sat in a 4000-line log. dnf_retry now
emits `::error title=dnf (<desktop>)::` with the last dnf problem lines, and
the COPR install in install-desktop.sh warns instead of swallowing a failure.
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_dnf_retry(tmp: Path, context: str) -> subprocess.CompletedProcess[str]:
    fake = tmp / "bin"
    fake.mkdir()
    dnf = fake / "dnf"
    dnf.write_text(
        textwrap.dedent(
            """\
            #!/bin/bash
            echo "Last metadata expiration check: 0:01:00 ago"
            echo " Problem: conflicting requests"
            echo "  - nothing provides libQt6Core.so.6(Qt_6.11)(64bit) needed by kf6-kwindowsystem-6.30.0"
            exit 1
            """
        )
    )
    dnf.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "TUNAOS_DNF_CONTEXT": context}
    return subprocess.run(
        ["bash", "-c", f"source {ROOT}/build_scripts/lib.sh; dnf_retry -y install x"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_unresolvable_transaction_is_annotated_with_the_problem(tmp_path: Path) -> None:
    res = run_dnf_retry(tmp_path, "niri")
    assert res.returncode != 0
    ann = [l for l in res.stderr.splitlines() if l.startswith("::error title=dnf (niri)::")]
    assert ann, res.stderr
    assert "nothing provides libQt6Core.so.6(Qt_6.11)" in ann[0]
    assert "\n" not in ann[0]


def test_copr_install_failure_is_not_silent() -> None:
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text(encoding="utf-8")
    assert "::warning title=dnf copr (" in text
