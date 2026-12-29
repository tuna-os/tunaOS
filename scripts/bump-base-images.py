#!/usr/bin/env python3
"""Move the provable base image pins to the current digest of their tag.

A variant is provable when its `tuna` flavor builds an image and only
tunaos.toml and root Containerfiles pin its base image, so the Tuna PR images
run proves the whole update. tests/test_renovate_gated_automerge.py derives the
same list. bump-base-images.yml runs this every day, because Renovate's limit of
three open PRs holds back its base image updates (tunaOS#6085).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("base_image_age", Path(__file__).with_name("check-base-image-age.py"))
age = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(age)


def _pinning_files(root: Path, image: str) -> list[str]:
    """Files that pin this image and tag and need a proof of their own."""
    listed = subprocess.run(
        ["git", "grep", "-lF", f"{image}@sha256:", "--", ".",
         ":!.github/workflows", ":!installer-medium", ":!tests", ":!docs", ":!.spektacular"],
        cwd=root, text=True, capture_output=True, check=True,
    )
    return listed.stdout.split()


def provable(root: Path) -> dict[str, dict]:
    variants = tomllib.loads((root / "tunaos.toml").read_text(encoding="utf-8"))["variants"]
    selected = {}
    for name, variant in variants.items():
        image, _, digest = variant.get("base_image", "").partition("@")
        if not digest or not any(f["id"] == "tuna" and f.get("build_image") for f in variant["flavors"]):
            continue
        if all(re.fullmatch(r"tunaos\.toml|Containerfile\.\w+", f) for f in _pinning_files(root, image)):
            selected[name] = variant
    return selected


def current_digest(variant: dict, client) -> str:
    """The digest of the tag, only if its image has every platform of the variant."""
    registry, repo, tag, _ = age.split_reference(variant["base_image"])
    headers, body = client.get(registry, f"manifests/{tag}", repo)
    digest = headers.get("Docker-Content-Digest", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("the registry gives no digest for the tag")
    document = json.loads(body)
    if "manifests" in document:
        found = {m.get("platform", {}).get("architecture") for m in document["manifests"]
                 if m.get("platform", {}).get("os") == "linux"}
    else:
        _, config = client.get(registry, f"blobs/{document['config']['digest']}", repo)
        found = {json.loads(config).get("architecture")}
    if missing := {p.split("/")[1] for p in variant["platforms"]} - found:
        raise ValueError(f"the tag has no image for {', '.join(sorted(missing))}")
    return digest


def stale(root: Path, client) -> list[str]:
    """Provable variants whose tag moved. Raises only if no tag can be read."""
    variants = provable(root)
    names, errors = [], []
    for name, variant in variants.items():
        try:
            if current_digest(variant, client) != variant["base_image"].partition("@")[2]:
                names.append(name)
        except (OSError, ValueError, KeyError) as error:
            errors.append(error)
            print(f"::warning::{name}: {error}", file=sys.stderr)
    if errors and len(errors) == len(variants):
        raise errors[0]
    return names


def update(root: Path, name: str, client) -> bool:
    """Rewrite the pin of one variant. False when it is current."""
    variants = provable(root)
    if name not in variants:
        raise ValueError(f"{name} is not provable; see {Path(__file__).name}")
    image, _, old = variants[name]["base_image"].partition("@")
    new = current_digest(variants[name], client)
    if new == old:
        return False
    for file in _pinning_files(root, image):
        path = root / file
        path.write_text(path.read_text(encoding="utf-8").replace(f"{image}@{old}", f"{image}@{new}"),
                        encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="print the stale provable variants")
    action.add_argument("--variant", help="update the pin of this variant")
    args = parser.parse_args()
    client = age.Registry()
    if args.list:
        print("".join(f"{name}\n" for name in stale(ROOT, client)), end="")
    else:
        changed = update(ROOT, args.variant, client)
        print(f"{args.variant}: {'updated' if changed else 'already current'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
