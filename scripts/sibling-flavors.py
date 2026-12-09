#!/usr/bin/env python3
"""Print the flavors of an in-tree sibling image that tunaos.toml declares.

The flavors are the desktops of the `[[sibling_images]]` record with the
given id, lowercased, in config order (with --base, `base` first). The build
workflow of an in-tree sibling (build-icefish.yml, build-snapper.yml) takes
its matrix from this output, so adding a desktop to the record is the change
that adds a tag to the build.

Usage:
  scripts/sibling-flavors.py --id ID [--base] [--root DIR]   JSON list
  scripts/sibling-flavors.py --id ID --field KEY [--root DIR]  one value
KEY is a top-level key of the record (image, ...) or `branding.<key>`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_config_module(root: Path = ROOT):
    spec = importlib.util.spec_from_file_location("sibling_flavors_config", root / "scripts/lib/tunaos_config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(config: dict, sibling_id: str) -> dict:
    records = [s for s in config.get("sibling_images", []) if s.get("id") == sibling_id]
    if len(records) != 1:
        raise SystemExit(
            f"tunaos.toml: expected one [[sibling_images]] record with id = \"{sibling_id}\", found {len(records)}"
        )
    return records[0]


def flavors(config: dict, sibling_id: str, base: bool = False) -> list[str]:
    result = (["base"] if base else []) + [str(d).lower() for d in record(config, sibling_id)["desktops"]]
    if not result:
        raise SystemExit(f"tunaos.toml: {sibling_id} declares no desktops")
    if len(set(result)) != len(result):
        raise SystemExit(f"tunaos.toml: {sibling_id} desktops repeat a flavor: {result}")
    return result


def field(config: dict, sibling_id: str, key: str) -> str:
    value: object = record(config, sibling_id)
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            raise SystemExit(f"tunaos.toml: {sibling_id} has no {key}")
        value = value[part]
    if not isinstance(value, str):
        raise SystemExit(f"tunaos.toml: {sibling_id}.{key} is not a string")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--id", required=True, dest="sibling_id")
    parser.add_argument("--base", action="store_true", help="put the `base` flavor first")
    parser.add_argument("--field", help="print this key of the record instead of the flavors")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    config = load_config_module().load(args.root / "tunaos.toml")
    if args.field:
        print(field(config, args.sibling_id, args.field))
    else:
        json.dump(flavors(config, args.sibling_id, args.base), sys.stdout)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
