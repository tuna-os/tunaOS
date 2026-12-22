"""tunaOS#5425: Probe-backed installer cells claim only measured architectures.

The resolver must limit a probe-backed cell to the architecture in its evidence,
and keep declared architectures when the evidence has no platform.

Falsification: Behavioural — reverting measured-platform filtering makes the
amd64-only fixture claim both declared architectures, failing the first test.
"""

import copy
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


def fixture():
    primary = copy.deepcopy(config.load())
    kde = next(flavor for flavor in primary["variants"]["marlin"]["flavors"] if flavor["id"] == "kde")
    kde["platforms"] = ["linux/amd64", "linux/arm64"]
    evidence = {
        "marlin:kde": {
            "platform": "linux/amd64",
            "facts": {"os_release": "ID=arch\n"},
            "probe": {
                "filesystem": "ext4",
                "bootloader": "systemd",
                "composeFsBackend": "true",
            },
        }
    }
    return primary, evidence


def test_probe_backed_cell_claims_only_its_measured_architecture():
    primary, evidence = fixture()

    rows = {row["cell"]: row for row in medium.resolve(primary, evidence=evidence, strict=False)}

    assert rows["marlin:kde"]["source"] == "probe"
    assert rows["marlin:kde"]["architectures"] == ["amd64"]


def test_probe_backed_cell_without_platform_evidence_keeps_declared_architectures():
    primary, evidence = fixture()
    evidence["marlin:kde"].pop("platform")

    rows = {row["cell"]: row for row in medium.resolve(primary, evidence=evidence, strict=False)}

    assert rows["marlin:kde"]["source"] == "probe"
    assert rows["marlin:kde"]["architectures"] == ["amd64", "arm64"]
