"""tunaOS#6331: nothing may choose a btrfs root for wahoo (Fedora ELN).

LUKS E2E run 52650008374 (wahoo:gnome, allow_btrfs=true): `mkfs.btrfs` passed,
then `mount` failed with `unknown filesystem type 'btrfs'`. The ELN kernel
builds btrfs.ko into kernel-modules-internal only, which no ELN repo publishes.

Falsification: behavioural. Fails when cell_filesystem() answers btrfs for any
wahoo cell, with or without probe evidence.
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


_spec = importlib.util.spec_from_file_location("c", ROOT / "scripts/lib/tunaos_config.py")
config = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(config)
medium = config.installer_medium_policy()


# base has no probe evidence, so it takes the base-image fallback.
@pytest.mark.parametrize("cell", ["wahoo:gnome", "wahoo:cosmic", "wahoo:kde", "wahoo:base"])
@pytest.mark.parametrize("evidence", [None, {}], ids=["measured", "no-evidence"])
def test_wahoo_never_gets_a_btrfs_root(cell, evidence):
    assert medium.cell_filesystem(config.load(ROOT / "tunaos.toml"), cell, evidence=evidence) == "xfs"
