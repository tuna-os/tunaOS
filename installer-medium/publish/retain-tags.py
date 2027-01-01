#!/usr/bin/env python3
"""Choose the ghcr.io package versions of one installer cell that retention deletes.

Usage: retain-tags.py DEST TAG KEEP VERSIONS_JSON

DEST is the registry repository (`ghcr.io/tuna-os/installer`). TAG is the cell
tag of the matrix row (`albacore-gnome`). VERSIONS_JSON is the output of
`gh api --paginate --slurp .../packages/container/<pkg>/versions` (a list of
pages) or one page (a list of versions). Prints one JSON object per line,
`{"id": ..., "tags": [...]}`, for each version to delete. Deletes nothing.

The rule (ADR 0018, Consequences: "We must set a retention rule"):

- A cell's dated tags are exactly `<TAG>-YYYYMMDD`. A prefix match is wrong:
  `bonito-gnome-` also matches `bonito-gnome-nvidia-20261217`, a tag of
  another cell.
- Keep the KEEP newest dated tags. Delete the version of each older one.
- Never delete a version that also carries a tag retention does not own: the
  moving cell tag `<TAG>`, a kept dated tag, or any tag of another cell.
  ghcr.io deletes a version with every tag on it.
- With an image version, delete its signature and attestation. cosign v3 puts
  them in untagged bundle manifests, and lists those in an index with the tag
  `sha256-<hex>` (ghcr.io has no referrers API). Without the index nothing
  names the bundles again, so read it first. If it cannot be read, keep the
  image version: the next run tries again.
"""

import json
import re
import subprocess
import sys

USAGE = "usage: retain-tags.py DEST TAG KEEP VERSIONS_JSON"


def flatten(pages):
    """`gh api --paginate --slurp` gives a list of pages; one page is a list of versions."""
    if pages and all(isinstance(page, list) for page in pages):
        return [version for page in pages for version in page]
    return list(pages)


def tags_of(version):
    return list(((version.get("metadata") or {}).get("container") or {}).get("tags") or [])


def registry_index(dest):
    """A reader of the index that a `sha256-<hex>` tag of DEST names."""

    def read(digest):
        out = subprocess.run(
            ["skopeo", "inspect", "--raw", f"docker://{dest}@{digest}"],
            capture_output=True, text=True, check=True, timeout=60,
        )
        return json.loads(out.stdout)

    return read


def plan(tag, keep, versions, read_index):
    """The versions to delete, oldest dated tag first."""
    if keep < 1:
        raise ValueError("keep must be at least 1: retention never deletes the newest medium")
    dated = re.compile(rf"{re.escape(tag)}-\d{{8}}")
    owner = {name: v for v in versions for name in tags_of(v) if dated.fullmatch(name)}
    old = set(sorted(owner)[:-keep])
    out, seen = [], set()

    def drop(version):
        if version["id"] not in seen:
            seen.add(version["id"])
            out.append({"id": version["id"], "tags": tags_of(version)})

    for name in sorted(old):
        version = owner[name]
        if version["id"] in seen:
            continue
        foreign = [t for t in tags_of(version) if t not in old]
        if foreign:
            print(f"retain-tags: keep {name}: its version also carries {foreign}", file=sys.stderr)
            continue
        referrer = "sha256-" + version["name"].removeprefix("sha256:")
        indexes = [v for v in versions if tags_of(v) == [referrer]]
        try:
            bundles = {row["digest"] for v in indexes for row in read_index(v["name"]).get("manifests", [])}
        except (subprocess.SubprocessError, OSError, ValueError, KeyError) as error:
            print(f"retain-tags: keep {name}: cannot read its signature index: {error}", file=sys.stderr)
            continue
        # The medium goes last: its dated tag is how a later run finds what an
        # interrupted one left, and the index is how it finds the bundles.
        for bundle in versions:
            # Only an untagged version: a tag means that something else names it.
            if bundle["name"] in bundles and not tags_of(bundle):
                drop(bundle)
        for index in indexes:
            drop(index)
        drop(version)
    return out


def main(argv):
    if len(argv) != 5:
        print(USAGE, file=sys.stderr)
        return 2
    dest, tag, keep, path = argv[1], argv[2], int(argv[3]), argv[4]
    with open(path, encoding="utf-8") as handle:
        versions = flatten(json.load(handle))
    for row in plan(tag, keep, versions, registry_index(dest)):
        print(json.dumps(row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
