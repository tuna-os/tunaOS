"""tunaOS#4506 / #5331: the tacklebox pin runs flatpak preinstall with a session bus.

With TACKLEBOX_FROM_SOURCE=1 every ISO build compiles tacklebox at the pin in
image-versions.yaml. At 02e12e8 the live baseline ran `flatpak preinstall
--system` in the customize container with no session bus, and the ISO build
stopped:

    error: Cannot autolaunch D-Bus without X11 $DISPLAY
    tbox-live-baseline: flatpak preinstall failed (exit 1)
    error: Recipe `iso` failed with exit code 1

(LUKS E2E run 46974912057, job 143799727573, yellowfin:gnome.) tacklebox#540
(eb13570) wraps the call in dbus-run-session. The owner's decision on #4506 is
to fix this in tacklebox, not to set TBOX_FLATPAK_PREINSTALL=0.

Falsification: structural. Put back the pin, or any earlier pin this file has
held, and the test fails.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# Every tacklebox pin image-versions.yaml held before tacklebox#540. Each one
# runs `flatpak preinstall` without a session bus.
PINS_WITHOUT_A_SESSION_BUS = {
    "02e12e8687c5fde78b0c801851216bc278057143",
    "453ffb4a9074895b5cc26230b1e374d8a2b436ab",
    "1427011a3d408e778a87ff29184bc0b0cb98e9ab",
    "bf89cf3669a25bee427623cd042e0dac93415b90",
    "77d5a2039ead0c5db8a479d5bf502782d266d6b4",
    "4b307e7f9b9f12fa48ea34d825add4c22675c824",
    "d3070b525bf1b812b81c22d32c8d51199eaa2e53",
    "ae93e9b5bacef49746cb1b08dc805c3149d7c9c8",
    "f3dd168bf15b235b554e497e7192a64a6563c4a4",
}


def test_tacklebox_pin_gives_flatpak_preinstall_a_session_bus() -> None:
    pin = yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]
    assert re.fullmatch(r"[0-9a-f]{40}", pin), pin
    assert pin not in PINS_WITHOUT_A_SESSION_BUS, (
        f"tacklebox {pin[:7]} runs flatpak preinstall with no session bus (tacklebox#540)"
    )
