"""An installer cell claims only the architectures its image evidence measured (tunaOS#5425).

marlin's aarch64 desktops build from tunaos.toml, but installer-medium/evidence
records linux/amd64 for them. A cell listing arm64 without an arm64 probe, and
without the seven-stage e2e, would claim a support nobody measured.

Falsification: a probe-backed row that lists an architecture the evidence did
not measure fails here. Red before the fix: marlin:kde listed amd64 and arm64.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


config = module("installer_medium_config", ROOT / "scripts/lib/tunaos_config.py")
medium = config.installer_medium_policy()


def test_marlin_kde_claims_only_the_measured_amd64_architecture():
    rows = {row["cell"]: row for row in medium.resolve(config.load(ROOT / "tunaos.toml"))}
    assert rows["marlin:kde"]["source"] == "probe"
    assert rows["marlin:kde"]["architectures"] == ["amd64"]
