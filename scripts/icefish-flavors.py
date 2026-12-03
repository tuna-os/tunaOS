#!/usr/bin/env python3
"""Print the Icefish flavors that tunaos.toml declares, as a JSON list.

The flavors are `base` and the desktops of the `[[sibling_images]]` record
with `id = "icefish"`, lowercased, in that order. flake.nix derives its
outputs from the same record, so the build matrix of build-icefish.yml and
the flake outputs come from one list.

Usage: scripts/icefish-flavors.py [--root DIR]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_config_module():
    spec = importlib.util.spec_from_file_location("icefish_flavors_config", ROOT / "scripts/lib/tunaos_config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def flavors(config: dict) -> list[str]:
    records = [s for s in config.get("sibling_images", []) if s.get("id") == "icefish"]
    if len(records) != 1:
        raise SystemExit(f"tunaos.toml: expected one [[sibling_images]] record with id = \"icefish\", found {len(records)}")
    result = ["base"] + [str(desktop).lower() for desktop in records[0]["desktops"]]
    if len(set(result)) != len(result):
        raise SystemExit(f"tunaos.toml: icefish desktops repeat a flavor: {result}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    config = load_config_module().load(args.root / "tunaos.toml")
    json.dump(flavors(config), sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
