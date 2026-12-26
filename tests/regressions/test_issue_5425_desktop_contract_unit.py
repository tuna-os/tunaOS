"""#5425: marlin:tuna on arm64 printed no desktop contract marker.

Run 51691671265: GDM started, then systemd stopped
tunaos-desktop-contract.service at its start limit, before the script reached
a marker. The same unit used Requires=display-manager.service, which would
also silence it after a failed display manager.

Falsification: restore `Requires=display-manager.service` or
`TimeoutStartSec=90` in the unit heredoc of install-desktop.sh, and the
matching test fails.
"""

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "build_scripts/desktop/install-desktop.sh"


def unit_lines() -> list[str]:
    match = re.search(
        r"cat >/usr/lib/systemd/system/tunaos-desktop-contract\.service <<EOF\n(.*?)\nEOF\n",
        SCRIPT.read_text(),
        re.DOTALL,
    )
    assert match, "the desktop contract unit heredoc is gone"
    return [line for line in match.group(1).splitlines() if not line.startswith("#")]


def test_failed_display_manager_does_not_skip_the_contract() -> None:
    lines = unit_lines()
    assert "Wants=display-manager.service" in lines
    assert "Requires=display-manager.service" not in lines


def test_start_limit_leaves_room_for_an_emulated_boot() -> None:
    limits = [int(x.split("=")[1]) for x in unit_lines() if x.startswith("TimeoutStartSec=")]
    assert limits and limits[0] >= 300
