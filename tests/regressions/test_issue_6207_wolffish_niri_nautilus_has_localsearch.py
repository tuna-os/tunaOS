"""tunaOS#6207: wolffish:niri ships LocalSearch with Nautilus.

Wolfi's nautilus package does not depend on localsearch, which ships the
org.freedesktop.Tracker3.Miner.Files settings schema that Nautilus reads at
start. wolffish:niri shipped Nautilus without it, and Files aborted before
showing a window: "GLib-GIO-ERROR **: Settings schema
'org.freedesktop.Tracker3.Miner.Files' is not installed" (Bootables VM
screenshots run 51708303070). The GNOME apk profile already named localsearch
and tinysparql.

Falsification: structural. Drop localsearch or tinysparql from the niri apk
list in tunaos.toml (as main had before tunaOS#6207) and the test fails.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402


def test_the_niri_apk_list_ships_localsearch_with_nautilus():
    document = tunaos_config.load()
    policy = {k: document[k] for k in ("package_groups", "desktops")}
    required = tunaos_packages.resolve(policy, "niri", manager="apk", os_id="wolfi")["sections"][-1][1]["required"]
    assert "nautilus" in required
    assert "localsearch" in required
    assert "tinysparql" in required
