"""tunaOS#5691: Yellowfin niri's Kitten build failed in DNF on both architectures.

Runs 50643369829 and 50642978659 failed niri on linux-amd64 and linux-arm64
while linux-amd64-v2 passed. The EL10 required list must not install a separate
polkit agent. polkit-gnome is absent from EPEL 10 and Kitten, and DMS supplies the agent.

Falsification: structural — add any of polkit-kde, polkit-kde-agent-1 or
polkit-gnome to the niri EL10 required list; this test fails.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config  # noqa: E402


def test_yellowfin_niri_el10_does_not_require_a_polkit_agent_package():
    required = set(
        tunaos_config.load()["desktops"]["niri"]["packages"]["el10"]["required"]
    )

    assert not {"polkit-kde", "polkit-kde-agent-1", "polkit-gnome"} & required
