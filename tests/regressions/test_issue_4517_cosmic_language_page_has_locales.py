"""COSMIC initial-setup language page is empty without locales (#4517).

cosmic-initial-setup lists `locale -a` minus C/POSIX. A base with only C,
C.utf8 and POSIX gives an empty page and a disabled Next. The desktop contract
runs verify-locales.sh at build time, so such a base fails the build.

Falsification: remove the verify-locales.sh block from
verify-desktop-experience.sh, or make the script accept a C/C.utf8/POSIX-only
list, and the tests fail.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/checks/verify-locales.sh"
CONTRACT = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
IMAGE_PATH = "/run/context/build_scripts/checks/verify-locales.sh"
REQUIRED = ["en_US", "de_DE", "fr_FR", "es_ES", "ja_JP", "zh_CN", "ar_EG", "hi_IN"]


def write_stub(path: Path, body: str) -> None:
    path.write_text(f"#!/usr/bin/env bash\n{body}\n")
    path.chmod(0o755)


def run_check(tmp_path: Path, locales: list[str], *args: str) -> subprocess.CompletedProcess[str]:
    listing = tmp_path / "listing"
    listing.write_text("".join(f"{name}\n" for name in locales))
    stubs = tmp_path / "bin"
    stubs.mkdir()
    write_stub(stubs / "locale", f'[[ "$*" == -a ]] && cat "{listing}"')
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}"}
    return subprocess.run([str(SCRIPT), *args], capture_output=True, text=True, env=env)


def full_list(suffix: str, filler: int = 250) -> list[str]:
    return ["C", "C.utf8", "POSIX"] + [f"{r}{suffix}" for r in REQUIRED] + [f"xx_{i:05d}{suffix}" for i in range(filler)]


@pytest.mark.parametrize("args", [(), ("fail",)])
def test_c_only_base_fails_in_fail_mode(tmp_path: Path, args: tuple[str, ...]) -> None:
    r = run_check(tmp_path, ["C", "C.utf8", "POSIX"], *args)
    assert r.returncode == 1
    assert "locales: 1 UTF-8 locales" in r.stdout


def test_c_only_base_only_warns_in_warn_mode(tmp_path: Path) -> None:
    r = run_check(tmp_path, ["C", "C.utf8", "POSIX"], "warn")
    assert r.returncode == 0
    assert "WARNING: locale -a lists 1 UTF-8 locales" in r.stderr


@pytest.mark.parametrize("suffix", [".utf8", ".UTF-8"])
def test_full_locale_list_passes(tmp_path: Path, suffix: str) -> None:
    r = run_check(tmp_path, full_list(suffix), "fail")
    assert r.returncode == 0, r.stderr


def test_list_longer_than_a_pipe_buffer_passes(tmp_path: Path) -> None:
    # `printf | grep -q` under pipefail reports a found locale as missing when
    # grep exits before printf has written the whole list (SIGPIPE).
    r = run_check(tmp_path, full_list(".utf8", 20000), "fail")
    assert r.returncode == 0, r.stderr


def test_empty_locale_output_prints_count_then_fails(tmp_path: Path) -> None:
    r = run_check(tmp_path, [], "fail")
    assert r.returncode == 1
    assert "locales: 0 UTF-8 locales" in r.stdout


def test_long_list_missing_the_required_locales_fails(tmp_path: Path) -> None:
    assert run_check(tmp_path, [f"xx_{i:03d}.utf8" for i in range(300)], "fail").returncode == 1


def test_unknown_mode_is_rejected(tmp_path: Path) -> None:
    assert run_check(tmp_path, full_list(".utf8"), "wran").returncode != 0


def contract_block() -> str:
    """The top-level `if` in the contract script that calls the locale check."""
    blocks = re.findall(r"^if .*?^fi\n", CONTRACT.read_text(), re.S | re.M)
    found = [b for b in blocks if IMAGE_PATH in b]
    assert len(found) == 1, "expected one block that calls verify-locales.sh"
    return found[0]


def run_block(tmp_path: Path, flags: dict[str, str], mode: str = "build", status: int = 0) -> subprocess.CompletedProcess[str]:
    stub = tmp_path / "verify-locales.sh"
    write_stub(stub, f'echo "called $*"\nexit {status}')
    env = {k: v for k, v in os.environ.items() if not k.startswith("IS_")}
    program = f"mode={mode}\n" + contract_block().replace(IMAGE_PATH, str(stub)) + "echo continued\n"
    return subprocess.run(["bash", "-euo", "pipefail", "-c", program], capture_output=True, text=True, env={**env, **flags})


@pytest.mark.parametrize(
    "flag,want",
    [(f"IS_{name}", "fail") for name in ("FEDORA", "ELN", "RHEL", "ALMALINUX", "ALMALINUXKITTEN", "CENTOS", "WOLFI")]
    + [(f"IS_{name}", "warn") for name in ("UBUNTU", "DEBIAN", "ARCH", "OPENSUSE")]
    + [(None, "warn")],
)
def test_contract_picks_the_mode_per_os(tmp_path: Path, flag: str | None, want: str) -> None:
    r = run_block(tmp_path, {flag: "true"} if flag else {})
    assert r.stdout == f"called {want}\ncontinued\n", r.stderr


@pytest.mark.parametrize("flag", ["IS_HUMMINGBIRD", "IS_GENTOO"])
def test_contract_skips_an_os_without_a_locale_set(tmp_path: Path, flag: str) -> None:
    # IS_FEDORA too: the skip must win over the fail list.
    r = run_block(tmp_path, {flag: "true", "IS_FEDORA": "true"})
    assert r.returncode == 0
    assert "called" not in r.stdout


def test_contract_does_not_check_locales_at_runtime(tmp_path: Path) -> None:
    r = run_block(tmp_path, {"IS_CENTOS": "true"}, mode="--runtime")
    assert r.stdout == "continued\n", r.stderr


def test_a_failed_locale_check_stops_the_contract(tmp_path: Path) -> None:
    r = run_block(tmp_path, {"IS_CENTOS": "true"}, status=1)
    assert r.returncode != 0
    assert "continued" not in r.stdout


def test_contract_checks_locales_before_any_desktop_branch() -> None:
    text = CONTRACT.read_text()
    assert text.index(contract_block()) < text.index('case "$desktop"')
