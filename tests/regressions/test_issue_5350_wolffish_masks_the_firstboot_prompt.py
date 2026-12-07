"""tunaOS#5350: wolffish booted to systemd-firstboot's console prompt.

#5528 installed Wolfi's systemd-firstboot package for the installer. The
package also links systemd-firstboot.service into sysinit.target.wants
(ConditionFirstBoot=yes, StandardInput=tty, --prompt-locale --prompt-keymap-auto
--prompt-timezone --prompt-root-password). On the next builds the Gates of
wolffish:gnome (run 47562171296) and wolffish:tuna (run 47562174971) showed an
"Initial Setup" screen on tty1, and TUNAOS_DESKTOP_CONTRACT_OK never appeared.

Containerfile.wolfi masks the unit in the base stage and checks that it is
masked, while keeping the systemd-firstboot binary the installer runs.

Falsification: delete the mask, or the binary check, and a test fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")


def _base_runs() -> list[str]:
    stage = re.sub(r"\\\n", " ", TEXT[TEXT.index("AS base\n"):TEXT.index("AS system\n")])
    return [line for line in stage.splitlines() if line.startswith("RUN ")]


def test_the_firstboot_prompt_is_masked():
    runs = [run for run in _base_runs() if "systemd-firstboot.service" in run]
    assert runs, "the base stage no longer masks systemd-firstboot.service"
    assert re.search(r"\bsystemctl mask systemd-firstboot\.service\b", runs[0])
    assert "is-enabled systemd-firstboot.service" in runs[0]


def test_the_installer_keeps_the_binary():
    runs = [run for run in _base_runs() if "systemd-firstboot.service" in run]
    assert runs and "command -v systemd-firstboot" in runs[0]
    install = next(run for run in _base_runs() if "apk add" in run and "bootc" in run)
    assert re.search(r"\bsystemd-firstboot\b", install)
