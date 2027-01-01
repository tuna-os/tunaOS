#!/usr/bin/env python3
"""Print the Icefish flavors that a change really alters, as a JSON list.

Nix names an image, and the VM tests of that image, by a hash of everything
that goes into them. If the hashes are the same in two trees, building and
booting the flavor from the second tree repeats the first. tunaos.toml triggers
build-icefish.yml, and most edits to it concern other variants.

A pull request compares with a tree of its base branch (--base). A push to main
compares each flavor with the commit of its published image (--published), not
with the previous commit: a failed, cancelled or superseded run published
nothing, and its change must still go out. A skipped flavor keeps its older
revision label.

flake.nix stamps the commit and its date into each image, and neither may count.
Both trees are path: flakes, which carry no commit. Nix dates such a flake by
the newest mtime in it, which is the time of the checkout, so both flake URLs
set the same lastModified.

Every flavor is printed when the comparison itself fails, so that a broken
comparison costs time and never a test.

Usage: scripts/icefish-changed-flavors.py (--base DIR | --published IMAGE)
       --head DIR --flavors JSON
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Outputs of the flake that the build job of a flavor builds.
OUTPUTS = (("packages", "image"), ("checks", "published-boot"), ("checks", "install-boot"))
# The niri-gpu job also runs this test of niri, and no other flavor has one.
GPU_OUTPUTS = {"niri": (("checks", "install-boot-gl"),)}
# One process evaluates one flavor of one tree, and frees its memory when it
# ends. All flavors in one process passed the 16 GB of a GitHub runner.
JOBS = 3
# What tests and publishes an image without being part of its derivations.
PUBLISHERS = (
    ".github/workflows/build-icefish.yml",
    "scripts/icefish-changed-flavors.py",
    "icefish/ci",
    # What icefish/ci/publish.sh and sign-key.sh run from outside icefish/ci.
    ".github/scripts/cosign-retry.sh",
    ".github/scripts/sbom-for-rekor.sh",
    "scripts/generate-sbom.sh",
)


def derivations(tree: Path, flavor: str) -> list[str | None]:
    """Derivation paths of the image and the VM tests of a flavor in a tree."""
    # An output that the tree lacks reads as null: a new flavor is a change.
    paths = " ".join(
        f'(let o = f.{output}.x86_64-linux; n = {json.dumps(f"{flavor}-{suffix}")}; in if o ? ${{n}} then o.${{n}}.drvPath else null)'
        for output, suffix in OUTPUTS + GPU_OUTPUTS.get(flavor, ())
    )
    expression = f'let f = builtins.getFlake "path:{tree.resolve()}?lastModified=1"; in [ {paths} ]'
    result = subprocess.run(
        ["nix", "eval", "--json", "--impure", "--expr", expression],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    return json.loads(result.stdout)


def published_revision(image: str, flavor: str) -> str:
    """The commit that the published image of a flavor was built from."""
    result = subprocess.run(
        ["skopeo", "inspect", "--no-tags", f"docker://{image}:{flavor}"],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    revision = (json.loads(result.stdout).get("Labels") or {}).get("org.opencontainers.image.revision", "")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError(f"no commit in the revision label: {revision!r}")
    return revision


def published_trees(image: str, head: Path, flavors: list[str], scratch: Path) -> dict[str, Path]:
    """A tree of the published commit of each flavor that can be compared."""
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(head), *args], check=True, stdout=subprocess.DEVNULL)

    trees: dict[str, Path] = {}
    for flavor in flavors:
        try:
            revision = published_revision(image, flavor)
            tree = scratch / revision
            # The checkout is shallow.
            present = subprocess.run(
                ["git", "-C", str(head), "cat-file", "-e", f"{revision}^{{commit}}"],
                check=False, stderr=subprocess.DEVNULL,
            )
            if present.returncode:
                git("fetch", "--quiet", "--depth=1", "origin", revision)
            git("diff", "--quiet", revision, "HEAD", "--", *PUBLISHERS)
            if not tree.exists():
                git("worktree", "add", "--quiet", "--detach", str(tree), revision)
            trees[flavor] = tree
        except (subprocess.CalledProcessError, OSError, ValueError) as error:
            print(f"::warning::Icefish {flavor} is built: no comparison with its published image: {error}",
                  file=sys.stderr)
    return trees


def changed(base: dict[str, list[str | None]], head: dict[str, list[str | None]]) -> list[str]:
    return [flavor for flavor in head if None in head[flavor] or head[flavor] != base.get(flavor)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    against = parser.add_mutually_exclusive_group(required=True)
    against.add_argument("--base", type=Path)
    against.add_argument("--published", metavar="IMAGE")
    parser.add_argument("--head", type=Path, required=True)
    parser.add_argument("--flavors", type=json.loads, required=True)
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as scratch, ThreadPoolExecutor(JOBS) as pool:
            if args.published:
                trees = published_trees(args.published, args.head, args.flavors, Path(scratch))
            else:
                trees = dict.fromkeys(args.flavors, args.base)
            base = {flavor: pool.submit(derivations, tree, flavor) for flavor, tree in trees.items()}
            head = {flavor: pool.submit(derivations, args.head, flavor) for flavor in args.flavors}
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
