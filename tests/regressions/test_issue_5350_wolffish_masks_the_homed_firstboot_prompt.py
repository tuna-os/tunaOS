"""tunaOS#5350: wolffish:gnome booted to homectl's "Create a User Account" prompt.

#5609 removed Wolfi's nonroot account so GDM would run GNOME Initial Setup.
With no regular account left, systemd-homed-firstboot.service
(ConditionFirstBoot=yes, StandardInput=tty, `homectl firstboot
--prompt-new-user`, Before=systemd-user-sessions.service) took tty1 and GDM
never started. The wolffish:gnome Gate of build-wolffish run 48298923528
failed with "nothing provably rendered", and its screenshot shows the prompt.

Containerfile.wolfi masks the unit in base-no-de, the first stage that
becomes a published image, and checks that it is masked.

Falsification: delete the mask and test_the_homed_firstboot_prompt_is_masked fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")


def _stage_runs(name: str) -> list[str]:
    """The RUN instructions of one named stage, with continuations joined."""
    parts = re.split(r"^FROM \S+ AS (\S+)\s*$", TEXT, flags=re.M)
    stages = dict(zip(parts[1::2], parts[2::2]))
    assert name in stages, f"Containerfile.wolfi has no stage named {name!r}"
    stage = re.sub(r"\\\n", " ", stages[name])
    return [line for line in stage.splitlines() if line.startswith("RUN ")]


def test_the_homed_firstboot_prompt_is_masked():
    runs = [run for run in _stage_runs("base-no-de")
            if "systemd-homed-firstboot.service" in run]
    mask = [run for run in runs
            if re.search(r"\bsystemctl mask systemd-homed-firstboot\.service\b", run)]
    assert mask, "base-no-de no longer masks systemd-homed-firstboot.service"
    assert any("is-enabled systemd-homed-firstboot.service" in run for run in mask), (
        "the mask must be checked in the same RUN, so a failed mask stops the build"
    )
