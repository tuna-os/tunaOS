"""tunaOS#5350: the wolffish install stopped at step=configure.

With blockdev in place (#5520), image-installer runs 47547973535
(wolffish:gnome) and 47548017402 (wolffish:tuna) got past partitioning on
both lanes, then fishermand logged: step=configure reason=internal_error
message="configuring the target: systemd-firstboot: exec:
\"systemd-firstboot\": executable file not found in $PATH". Wolfi ships
systemd-firstboot in its own package. The live medium pins only
systemd-repart and systemd-cryptenroll; the rest of the configure step's
systemd tools come from the image.

Containerfile.wolfi now installs systemd-firstboot, and the installer-tools
check also covers the configure step: systemd-firstboot, localectl,
timedatectl, systemctl, bootctl, chpasswd and passwd.

Falsification: drop systemd-firstboot from the base install or from the
check and the tests fail.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")


def _stage(name: str, end: str) -> str:
    return re.sub(r"\\\n", " ", TEXT[TEXT.index(f"AS {name}\n"):TEXT.index(end)])


def test_the_base_stage_installs_systemd_firstboot():
    base = _stage("base", "AS system\n")
    install = next(line for line in base.splitlines() if "apk add" in line and "bootc" in line)
    assert re.search(r"\bsystemd-firstboot\b", install)


def test_the_installer_tool_check_covers_the_configure_step():
    final = _stage("base-no-de", "LABEL containers.bootc")
    check = next(line for line in final.splitlines()
                 if line.startswith("RUN ") and "command -v" in line and "blockdev" in line)
    for tool in ("systemd-firstboot", "localectl", "timedatectl", "systemctl", "bootctl",
                 "chpasswd", "passwd"):
        assert re.search(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", check), tool
