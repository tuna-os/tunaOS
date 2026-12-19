"""tunaOS#5350: the wolffish:gnome installer showed an empty language list.

image-installer run 47486712057 booted the wolffish:gnome live medium to the
installer's Welcome page with no language under "Search languages". The image
had glibc-locales, but Wolfi's package holds only the locale sources:
/usr/lib/locale had C.utf8 alone and `locale -a` listed 3 entries.

install-desktop.sh's apk path now installs localedef and compiles a UTF-8
locale for every source locale (tunaos_wolfi_compile_locales; 347 locales,
198 MiB, measured in wolfi-base), then fails the build when `locale -a` is
short or misses a required locale.

Falsification: behavioural. Drop the call on the apk path and
test_the_apk_path_compiles_its_locales fails; weaken the count or the
required list and test_a_short_locale_list_fails_the_build fails.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/desktop/install-desktop.sh"
REQUIRED = ["en_US.utf8", "de_DE.utf8", "fr_FR.utf8", "es_ES.utf8",
            "ja_JP.utf8", "zh_CN.utf8", "ar_EG.utf8", "hi_IN.utf8"]


def _function() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(r"^tunaos_wolfi_compile_locales\(\) \{\n.*?^\}\n", text, re.S | re.M)
    assert m, "tunaos_wolfi_compile_locales is gone"
    return m.group(0)


def _run(tmp_path: Path, listed: list[str]) -> subprocess.CompletedProcess:
    """Run the function with localedef doing nothing and `locale -a` stubbed."""
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    (stubs / "find").write_text("#!/bin/sh\nexit 0\n")
    (stubs / "localedef").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "list").write_text("".join(f"{name}\n" for name in listed))
    (stubs / "locale").write_text(f"#!/bin/sh\ncat {tmp_path / 'list'}\n")
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}"}
    return subprocess.run(["bash", "-euo", "pipefail", "-c", _function() + "tunaos_wolfi_compile_locales\n"],
                          capture_output=True, text=True, env=env)


def full_list(count: int) -> list[str]:
    filler = [f"x{i:03d}_XX.utf8" for i in range(count - len(REQUIRED))]
    return ["C", "C.utf8", "POSIX", *REQUIRED, *filler]


def test_the_apk_path_compiles_its_locales():
    text = SCRIPT.read_text(encoding="utf-8")
    assert re.search(r"^apk\) _TD_LOCALES=\([^)]*\blocaledef\b", text, re.M)
    call = re.search(r'if \[\[ "\$\{_TD_OS\}" == apk \]\]; then\n\ttunaos_wolfi_compile_locales\n', text)
    assert call, "the apk path no longer calls tunaos_wolfi_compile_locales"
    assert text.index("tunaos_wolfi_compile_locales() {") < call.start()


def test_a_full_locale_list_passes(tmp_path):
    proc = _run(tmp_path, full_list(347))
    assert proc.returncode == 0, proc.stderr


def test_a_short_locale_list_fails_the_build(tmp_path):
    # What the published image had: C, C.utf8 and POSIX only.
    assert _run(tmp_path, ["C", "C.utf8", "POSIX"]).returncode != 0
    # Every required locale but few others: the language list is still short.
    assert _run(tmp_path, ["C", "C.utf8", "POSIX", *REQUIRED]).returncode != 0
    # Many locales but no German one still fails.
    without_german = [name for name in full_list(347) if name != "de_DE.utf8"]
    proc = _run(tmp_path, without_german)
    assert proc.returncode != 0
    assert "de_DE.utf8" in proc.stderr
