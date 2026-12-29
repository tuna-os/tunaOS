#!/usr/bin/env python3
"""Print the Icefish flavors that a change really alters, as a JSON list.

Nix names an image, and the VM tests of that image, by a hash of everything
that goes into them. If the hashes are the same in two trees, building and
booting the flavor from the second tree repeats the first. tunaos.toml triggers
build-icefish.yml, and most edits to it concern other variants.

Both trees first get the same file times. A "path:" flake takes its
lastModifiedDate from them, and flake.nix stamps it into the images, so two
checkouts made a few seconds apart would never compare as equal.

Every flavor is printed when the comparison itself fails, so that a broken
comparison costs time and never a test.

Usage: scripts/icefish-changed-flavors.py --base DIR --head DIR --flavors JSON
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Outputs of the flake that the build job of a flavor builds.
OUTPUTS = (("packages", "image"), ("checks", "published-boot"), ("checks", "install-boot"))
# One process evaluates one flavor of one tree, and frees its memory when it
# ends. All flavors in one process passed the 16 GB of a GitHub runner.
JOBS = 3
# The file time given to both trees. Any fixed time does.
MTIME = 315532800  # 1980-01-01


def level_mtimes(tree: Path) -> None:
    """Give a tree and all in it the same modification time."""
    os.utime(tree, (MTIME, MTIME))
    for directory, folders, files in os.walk(tree):
        for name in folders + files:
            os.utime(os.path.join(directory, name), (MTIME, MTIME), follow_symlinks=False)


def derivations(tree: Path, flavor: str) -> list[str | None]:
    """Derivation paths of the image and the VM tests of a flavor in a tree."""
    # An output that the tree lacks reads as null: a new flavor is a change.
    paths = " ".join(
        f'(let o = f.{output}.x86_64-linux; n = {json.dumps(f"{flavor}-{suffix}")}; in if o ? ${{n}} then o.${{n}}.drvPath else null)'
        for output, suffix in OUTPUTS
    )
    expression = f'let f = builtins.getFlake "path:{tree.resolve()}"; in [ {paths} ]'
    result = subprocess.run(
        ["nix", "eval", "--json", "--impure", "--expr", expression],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    return json.loads(result.stdout)


def changed(base: dict[str, list[str | None]], head: dict[str, list[str | None]]) -> list[str]:
    return [flavor for flavor in head if None in head[flavor] or head[flavor] != base.get(flavor)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--head", type=Path, required=True)
    parser.add_argument("--flavors", type=json.loads, required=True)
    args = parser.parse_args(argv)
    try:
        for tree in (args.base, args.head):
            if tree.exists():
                level_mtimes(tree)
        with ThreadPoolExecutor(JOBS) as pool:
            base, head = (
                {flavor: pool.submit(derivations, tree, flavor) for flavor in args.flavors}
                for tree in (args.base, args.head)
            )
            flavors = changed(
                {flavor: paths.result() for flavor, paths in base.items()},
                {flavor: paths.result() for flavor, paths in head.items()},
            )
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError) as error:
        print(f"::warning::Cannot compare the Icefish flavors, so all of them are built: {error}", file=sys.stderr)
        flavors = args.flavors
    print(json.dumps(flavors))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
