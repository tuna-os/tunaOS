"""tunaOS#4843: the sid toolchain build broke because a second apt install in the
bootc RUN step was never built on a PR (runs 50513609352, 50515644088).

Falsification: source-pattern -- re-adding an apt-get install to the bootc
step, moving the -dev packages out of build-deps, or running the push steps on
pull_request turns it red.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CF = (ROOT / "toolchain/Containerfile.debian").read_text()
WF = (ROOT / ".github/workflows/build-toolchain.yml").read_text()
DEV = ("libselinux1-dev", "libsystemd-dev", "libclang-dev")


def _run_blocks() -> list[str]:
    return re.split(r"\n(?=RUN )", CF)


def test_bootc_step_has_no_apt_install() -> None:
    (step,) = [b for b in _run_blocks() if "make install-all DESTDIR=/output" in b]
    assert "apt-get" not in step


def test_dev_packages_in_build_deps_install() -> None:
    (deps,) = [b for b in _run_blocks() if "build-essential" in b]
    for pkg in DEV:
        assert pkg in deps


def test_sid_ostree_install_prints_resolver_reason() -> None:
    assert re.search(r"Debug::pkgProblemResolver=yes\s+libostree-dev", CF)


def test_pull_request_builds_but_does_not_push() -> None:
    assert re.search(r"^  pull_request:\n    paths:", WF, re.M)
    for p in ("toolchain/**", "scripts/bootc-candidate.py", ".github/workflows/build-toolchain.yml"):
        assert p in WF.split("pull_request:")[1].split("# Renovate")[0]
    for step in ("Log in to ghcr.io", "Push OCI artifact"):
        block = WF.split(f"- name: {step}\n")[1].split("\n      - name:")[0]
        assert "if: github.event_name != 'pull_request'" in block
