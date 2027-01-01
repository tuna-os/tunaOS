"""tunaOS#5955: the tacklebox pin can install flatpaks that have extra data.

Every live overlay whose image declares Compass or Decks failed, so the
published overlays went stale and kept an old installer:

    Installing app/org.tunaos.compass/x86_64/stable
    bwrap: Failed to make / slave: Permission denied
    Error: Failed to install org.tunaos.compass: While trying to apply extra
    data: apply_extra script failed, exit status 256

(live-overlay.yml run 50566183122, skipjack:kde-nvidia.) flatpak unpacks extra
data in a bwrap sandbox, and podman's AppArmor profile and read-only /proc/sys
stopped it. tacklebox#600 lifts both for that step. The behaviour itself is
tested there, by the customize-sandbox CI job.

Falsification: structural. Put back the pin, or any earlier pin this file has
held, and the test fails.
"""

from __future__ import annotations

import re
import runpy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# Older pins fail earlier, in the same step (#4506).
OLDER_PINS = runpy.run_path(
    str(Path(__file__).with_name("test_issue_4506_tacklebox_preinstall_has_a_session_bus.py"))
)["PINS_WITHOUT_A_SESSION_BUS"]
PINS_THAT_REFUSE_APPLY_EXTRA = OLDER_PINS | {"eb1357059cd6cee75c4084faa8d8dea289b60ecf"}


def test_tacklebox_pin_installs_flatpaks_with_extra_data() -> None:
    pin = yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]
    assert re.fullmatch(r"[0-9a-f]{40}", pin), pin
    assert pin not in PINS_THAT_REFUSE_APPLY_EXTRA, (
        f"tacklebox {pin[:7]} cannot install Compass or Decks in a live overlay (tacklebox#600)"
    )
