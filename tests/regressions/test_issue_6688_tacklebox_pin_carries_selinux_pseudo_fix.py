"""tunaOS#6688: the tacklebox pin must carry tacklebox#632 (a7877b5).

At 2f57899 the runner's mksquashfs 4.6.1 aborted with `malloc(): corrupted top
size` on the selinux-pseudo file, so live roots were unlabelled and booted
Permissive (runs 52000369419, 52343180343; tunaOS#6107). Older pins named
here predate the fix.
Falsification: structural — set the `tacklebox` pin in image-versions.yaml back
to 2f57899 (or any older pin listed here); the pin test goes red.
"""

from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[2]
OLD_PINS = (
    "2f57899", "fd95174", "4fa6041", "bf89cf3", "1427011",
    "453ffb4", "02e12e8", "eb13570", "401e9e4", "d5324fb",
)


def _pin() -> str:
    return yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]


def test_tacklebox_pin_is_a_full_sha() -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", _pin())


def test_tacklebox_pin_is_not_before_the_pseudo_file_fix() -> None:
    assert not _pin().startswith(OLD_PINS)
