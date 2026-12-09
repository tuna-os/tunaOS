#!/usr/bin/env python3
"""Print the Icefish flavors that tunaos.toml declares, as a JSON list.

The flavors are `base` and the desktops of the `[[sibling_images]]` record
with `id = "icefish"`, lowercased, in that order. flake.nix derives its
outputs from the same record, so the build matrix of build-icefish.yml and
the flake outputs come from one list. scripts/sibling-flavors.py reads the
record; this is its Icefish call.

Usage: scripts/icefish-flavors.py [--root DIR]
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    spec = importlib.util.spec_from_file_location("sibling_flavors", ROOT / "scripts/sibling-flavors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(["--id", "icefish", "--base", "--root", str(args.root)])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
