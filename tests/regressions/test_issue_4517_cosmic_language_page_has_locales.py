"""COSMIC initial-setup language page is empty without locales (#4517).

cosmic-initial-setup lists `locale -a` minus C/POSIX. A base with only C,
C.utf8 and POSIX gives an empty page and a disabled Next. The build must fail
on such a base, for every OS that installs a locale set.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/desktop/install-desktop.sh"
TEXT = SCRIPT.read_text()
START = "# ── Every language"
END = "# ── No first-run account wizard"
BLOCK = TEXT[TEXT.index(START) : TEXT.index(END)]


def function_source() -> str:
    m = re.search(r"^tunaos_assert_locales\(\) \{\n.*?^\}\n", TEXT, re.S | re.M)
    assert m, "tunaos_assert_locales is missing"
    return m.group(0)


@pytest.mark.parametrize("os_section", ["el10", "fedora", "rawhide", "eln", "apt", "zypper", "pacman", "apk"])
def test_assert_is_reached_after_the_locale_install(os_section: str) -> None:
    program = (
        'pkg_install() { echo "install $*"; }\n'
        "tunaos_wolfi_compile_locales() { echo compile; }\n"
        "tunaos_assert_locales() { echo assert; }\n"
        f"_TD_OS={os_section}\n" + BLOCK
    )
    out = subprocess.run(["bash", "-c", program], check=True, capture_output=True, text=True).stdout.split("\n")
    out = [line for line in out if line]
    assert out[0].startswith("install ")
    assert out[-1] == "assert"
    assert not re.search(r"^exit\b", BLOCK, re.M)


@pytest.mark.parametrize("os_section", ["hummingbird", "emerge"])
def test_assert_is_not_called_without_a_locale_set(os_section: str) -> None:
    program = f"tunaos_assert_locales() {{ echo assert; }}\n_TD_OS={os_section}\n" + BLOCK
    out = subprocess.run(["bash", "-c", program], check=True, capture_output=True, text=True).stdout
    assert out == ""


def run_assert(locales: list[str]) -> subprocess.CompletedProcess[str]:
    listing = "\n".join(locales)
    program = f"locale() {{ cat <<'EOF'\n{listing}\nEOF\n}}\n" + function_source() + "\ntunaos_assert_locales\n"
    return subprocess.run(["bash", "-c", program], capture_output=True, text=True)


def test_c_only_base_fails_the_build() -> None:
    assert run_assert(["C", "C.utf8", "POSIX"]).returncode != 0


def test_full_locale_list_passes() -> None:
    required = ["en_US", "de_DE", "fr_FR", "es_ES", "ja_JP", "zh_CN", "ar_EG", "hi_IN"]
    full = ["C", "C.utf8", "POSIX"] + [f"{r}.utf8" for r in required]
    full += [f"xx_{i:03d}.utf8" for i in range(250)]
    assert run_assert(full).returncode == 0


def test_long_list_missing_a_required_locale_fails() -> None:
    assert run_assert([f"xx_{i:03d}.utf8" for i in range(300)]).returncode != 0
