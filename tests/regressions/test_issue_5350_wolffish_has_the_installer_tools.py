"""tunaOS#5350: the wolffish:gnome install stopped at its first step.

image-installer run 47533356562 passed live-boot and installer-pages on both
lanes, then the installer showed "Installation Failed". fishermand logged:
step=partition reason=repart_failed message="reading the sector size of
/dev/vda: blockdev: exec: \"blockdev\": executable file not found in $PATH".
Wolfi packages util-linux one tool per package, and the image had no
blockdev (and no partprobe, from parted).

Containerfile.wolfi now installs blockdev and parted, and base-no-de fails
the build when a tool of the installer's ext4/LUKS path is missing.

Falsification: drop blockdev or parted from the base install, or blockdev
from the check, and the tests fail.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")


def _stage(name: str, end: str) -> str:
    return re.sub(r"\\\n", " ", TEXT[TEXT.index(f"AS {name}\n"):TEXT.index(end)])


def test_the_base_stage_installs_blockdev_and_parted():
    base = _stage("base", "AS system\n")
    install = next(line for line in base.splitlines() if "apk add" in line and "bootc" in line)
    assert re.search(r"\bblockdev\b", install)
    assert re.search(r"\bparted\b", install)


def test_the_build_fails_without_an_installer_tool():
    final = _stage("base-no-de", "LABEL containers.bootc")
    check = next(line for line in final.splitlines()
                 if line.startswith("RUN ") and "command -v" in line and "blockdev" in line)
    for tool in ("blockdev", "partprobe", "sfdisk", "cryptsetup", "mkfs.ext4", "mkfs.fat", "bootc"):
        assert re.search(rf"\b{re.escape(tool)}\b", check), tool
    assert "exit 1" in check
