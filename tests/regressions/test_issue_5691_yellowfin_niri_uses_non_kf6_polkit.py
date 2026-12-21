"""tunaOS#5691: Yellowfin niri's Kitten build failed in DNF on both architectures.

Runs 50643369829 and 50642978659 failed niri on linux-amd64 and linux-arm64
while linux-amd64-v2 passed. The required EL10 package list must avoid the
Qt/KF6-backed polkit-kde agent and select polkit-gnome instead.

Falsification: structural — restore polkit-kde in the niri EL10 required list
and remove polkit-gnome; this test fails.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config  # noqa: E402


def test_yellowfin_niri_el10_uses_a_non_kf6_polkit_agent():
    required = set(
        tunaos_config.load()["desktops"]["niri"]["packages"]["el10"]["required"]
    )

    assert not {"polkit-kde", "polkit-kde-agent-1"} & required
    assert "polkit-gnome" in required
