"""tunaOS#6005: an app from the store gets the display slots of the session.

On classic, snapd offers its own wayland and x11 slots. The session snap has
them too, so a store app had two candidates and snapd connected none. The app
then had no display and never opened. The snapd patch removes snapd's own two
slots; its unit test in the patch covers the connection itself.

The tests hold: the patch turns off exactly these two implicit slots, and the
lifecycle report tells an app that stays open from one that exits, without
stopping the build.

Falsification: behavioural for the report, which runs the real function with
a stub SSH: accept any exit status and the "exits" case fails. Structural for
the patch: drop either interface from it and
test_snapd_offers_no_display_slot_of_its_own fails.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()
PATCH = (ROOT / "snapper/snapd/0003-session-snap-display-slots.patch").read_text()


def test_snapd_offers_no_display_slot_of_its_own():
    for name in ("wayland", "x11"):
        part = PATCH.split(f"+++ b/interfaces/builtin/{name}.go\n")[1].split("\ndiff --git ")[0]
        assert re.search(r"^-\s+implicitOnClassic:\s+true,$", part, re.MULTILINE | re.IGNORECASE)
        assert re.search(r"^\+\s+implicitOnClassic:\s+false,$", part, re.MULTILINE | re.IGNORECASE)


def test_the_greeter_snap_is_no_candidate_on_other_desktops():
    # snapd reads the file that seed_overlay writes: "<snap> <session type>".
    marker = "/usr/share/snapper/session"
    assert marker in PATCH and f'"$o{marker}"' in CI
    assert PATCH.count("return slotOfUserSession(slot)") == 2
    assert "TestStoreAppSkipsGreeterDisplay" in PATCH


@pytest.mark.parametrize(("status", "is_open"), [(124, True), (1, False)])
def test_the_report_tells_an_open_app_from_a_dead_one(tmp_path, status, is_open):
    function = re.search(r"^STORE_APP=.*?^\}$", CI, re.MULTILINE | re.DOTALL).group(0)
    script = f"""set -euo pipefail
EV={tmp_path}; DESKTOP=gnome
log() {{ :; }}
sshg() {{ echo store-app-exit={status}; }}
{function}
store_app_report"""
    out = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True).stdout
    assert ("::warning::" not in out) is is_open
    assert ("stayed open" in (tmp_path / "facts.txt").read_text()) is is_open
