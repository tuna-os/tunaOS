"""tunaOS#6079: the AlmaLinux `base` flavor never ran the policy store step.

Skipjack, install-desktop.sh and Containerfile.overlay run
selinux-policy-store.sh and its gate. The AlmaLinux branch of
10-base-packages.sh runs package transactions too, and the `base` flavor has no
later step, so it could ship mismatched modules with a green build.

Falsification: the real AlmaLinux branch runs with stub dnf and rpm, and logging
stubs in place of the four SELinux scripts. Take a call out, or move it before
the last transaction of the branch or before the restore, and the log differs.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = (
    "selinux-policy-store.sh",
    "checks/verify-selinux-policy-store.sh",
    "selinux-home-labels.sh",
    "checks/verify-selinux-home-labels.sh",
)


def branch() -> str:
    """The `else` branch of 10-base-packages.sh that installs on EL10."""
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text(encoding="utf-8")
    block = script.split("\t\tsystemd-oomd-defaults \\\n\t\tunzip\nelse\n", 1)[1]
    return block.split("\nfi\n\ndnf -y remove console-login-helper-messages", 1)[0]


def run_branch(tmp_path: Path, flags: str, failing: str = "") -> tuple[subprocess.CompletedProcess, list[str]]:
    log = tmp_path / "log"
    scripts = tmp_path / "build_scripts"
    for name in SCRIPTS:
        stub = scripts / name
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(f"#!/bin/sh\necho {name} >>{log}\nexit {int(name == failing)}\n")
        stub.chmod(0o755)
    stubs = f"""set -euo pipefail
{flags}
MAJOR_VERSION_NUMBER=10
base_edits_save() {{ :; }}
base_edits_restore() {{ echo restore >>{log}; }}
source() {{ :; }}
dnf() {{ echo dnf >>{log}; }}
dnf_retry() {{ echo dnf >>{log}; }}
crb() {{ :; }}
curl() {{ :; }}
sed() {{ :; }}
ffmpeg() {{ echo " h264  hevc "; }}
is_x86_64_v2() {{ return 1; }}
"""
    body = branch().replace("/run/context/", f"{tmp_path}/").replace("/usr/bin/crb", "crb")
    result = subprocess.run(["bash", "-c", f"{stubs}{body}\necho reached-the-end"],
                            check=False, text=True, capture_output=True)
    return result, log.read_text().split()


ALMA = [
    "IS_ALMALINUX=true\nIS_ALMALINUXKITTEN=false\nIS_RHEL=false",
    "IS_ALMALINUX=false\nIS_ALMALINUXKITTEN=true\nIS_RHEL=false",
]


@pytest.mark.parametrize("flags", ALMA)
def test_the_store_step_and_its_gate_follow_the_last_transaction_and_the_restore(tmp_path: Path, flags: str) -> None:
    result, log = run_branch(tmp_path, flags)
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    assert "dnf" in log
    last_dnf = max(i for i, line in enumerate(log) if line == "dnf")
    assert log[last_dnf + 1:] == ["restore", *SCRIPTS]


@pytest.mark.parametrize("flags", ALMA)
def test_a_failing_gate_fails_the_build(tmp_path: Path, flags: str) -> None:
    result, _log = run_branch(tmp_path, flags, failing="checks/verify-selinux-policy-store.sh")
    assert result.returncode != 0 and "reached-the-end" not in result.stdout
