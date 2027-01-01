"""tunaOS#5842: wolffish drew its disk passphrase prompt without words.

The initramfs is built in the base stage of Containerfile.wolfi, which had no
fc-match and no font. plymouth-set-theme.sh then shipped no label font and
dracut-config.sh only warned (Build Wolffish run 52932097536), so an encrypted
install that does not unlock with the TPM showed a picture and no question.

The base now installs fontconfig and a font, and the build fails when the
initramfs lacks a part that plymouth needs to draw text.

Falsification: drop a package, or an item of the check, and a test fails.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
GOOD = """\
-rwxr-xr-x   1 root root  14480 Jan  1  1970 usr/lib/plymouth/label-pango.so
-rwxr-xr-x   1 root root  18576 Jan  1  1970 usr/bin/fc-match
-rw-r--r--   1 root root   2716 Jan  1  1970 etc/fonts/fonts.conf
-rw-r--r--   1 root root 757076 Jan  1  1970 usr/share/fonts/ttf-dejavu/DejaVuSans.ttf
"""


def _check(tmp_path: Path, listing: str) -> int:
    loops = re.findall(r"for item in .*?done;", TEXT, re.DOTALL)
    assert len(loops) == 1, loops
    path = tmp_path / "initramfs.list"
    path.write_text(listing, encoding="utf-8")
    script = loops[0].replace("/tmp/initramfs.list", str(path))
    return subprocess.run(
        ["sh", "-euc", script], capture_output=True, text=True, check=False
    ).returncode


def test_the_base_installs_a_font_before_the_initramfs():
    base = re.sub(r"\\\n", " ", TEXT[TEXT.index("AS base\n") : TEXT.index("AS system\n")])
    install = next(line for line in base.splitlines() if "apk add" in line and "plymouth" in line)
    assert {"fontconfig", "ttf-dejavu"} <= set(install.replace(";", " ").split())


def test_the_check_follows_the_initramfs_build():
    assert TEXT.index("dracut --force") < TEXT.index("for item in ")


def test_a_complete_initramfs_passes(tmp_path):
    assert _check(tmp_path, GOOD) == 0


@pytest.mark.parametrize("line", range(4))
def test_each_missing_part_fails_the_build(tmp_path, line):
    lines = GOOD.splitlines(keepends=True)
    del lines[line]
    assert _check(tmp_path, "".join(lines)) != 0
