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
import runpy

import yaml

ROOT = Path(__file__).resolve().parents[2]

ZSTD_PINS = runpy.run_path(
    str(Path(__file__).with_name("test_issue_6242_tacklebox_reads_zstd_payload_layers.py"))
)["PINS_THAT_REFUSE_ZSTD_LAYERS"]
PINS_BEFORE_THE_PSEUDO_FILE_FIX = ZSTD_PINS | {
    "2f57899d6fd5923c494fe7597fcd8dae53b32f57",
    "fd95174432b854a6135600b6c321b3ef01b4bc2d",
    "4fa604115dfa2e6356c68bde85a191c6620ebea1",
    "9312b24338b689a53f14dc59f28615c4e83273cf",
    "dca2b63c1c647dca46d2866eb8dcb8864e4ab0b0",
    "320a1a459511b9d056d67e9301ec5fed02858f44",
    "86da45b29a8d7ade640ef669ac18100659347903",
    "3b4598273efb2f71d17515947e442f0e6b26a6c5",
    "e3625d5155b77ffedbd110eacbaa8c551c2bd24b",
    "75c837b39d9dcb360509c49d2e0306621dced904",
}
# Pins known only by prefix, from the image-versions.yaml comments.
OLD_PIN_PREFIXES = (
    "2f57899", "fd95174", "4fa6041", "bf89cf3", "1427011",
    "453ffb4", "02e12e8", "eb13570", "401e9e4", "d5324fb",
    "d5dc98a", "4e9e632", "c60ef57", "7d1685c", "a8f1f0c",
)


def _pin() -> str:
    return yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]


def test_tacklebox_pin_is_a_full_sha() -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", _pin())


def test_tacklebox_pin_is_not_before_the_pseudo_file_fix() -> None:
    assert _pin() not in PINS_BEFORE_THE_PSEUDO_FILE_FIX
    assert not _pin().startswith(OLD_PIN_PREFIXES)
