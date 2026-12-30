#!/usr/bin/env python3
"""Print 1 if the installer may write a btrfs root for this cell, else 0 (#4906).

An explicit TUNAOS_INSTALLER_ALLOW_BTRFS wins. Unset or empty, only a cell in
tunaos.toml [installer] btrfs_cells gets 1. build-iso-tacklebox.sh and
iso-e2e.sh both ask here, so the ISO recipe and the E2E recipe agree.

Usage: btrfs_default.py VARIANT FLAVOR
       btrfs_default.py --iso PATH    (cell read from the ISO file name)
"""
import os
import re
import sys
from pathlib import Path

import tunaos_config

CONFIG = Path(__file__).resolve().parents[2] / "tunaos.toml"


def listed_cells():
    data = tunaos_config.parse(CONFIG.read_bytes(), CONFIG)
    return data.get("installer", {}).get("btrfs_cells", [])


def iso_matches(path, cell):
    """True for tunaos-V-F.iso and V-F-<version>-<arch>.iso, not V-F-hwe-..."""
    name = Path(path).name.removesuffix(".iso").removeprefix("tunaos-")
    return re.fullmatch(re.escape(cell.replace(":", "-")) + r"(-[0-9].*)?", name) is not None


def main(argv):
    explicit = os.environ.get("TUNAOS_INSTALLER_ALLOW_BTRFS", "")
    if explicit:
        return "1" if explicit == "1" else "0"
    if argv[0] == "--iso":
        return "1" if any(iso_matches(argv[1], c) for c in listed_cells()) else "0"
    return "1" if ":".join(argv) in listed_cells() else "0"


if __name__ == "__main__":
    print(main(sys.argv[1:]))
