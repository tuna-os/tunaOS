#!/usr/bin/env python3
"""Choose the ghcr.io package versions of one installer cell that retention deletes.

Usage: retain-tags.py TAG KEEP VERSIONS_JSON

TAG is the cell tag of the matrix row (`albacore-gnome`). VERSIONS_JSON is
the output of `gh api --paginate --slurp .../packages/container/<pkg>/versions`
(a list of pages) or one page (a list of versions). Prints one JSON object per
line, `{"id": ..., "tags": [...]}`, for each version to delete.

The rule (ADR 0018, Consequences: "We must set a retention rule"):

- A cell's dated tags are exactly `<TAG>-YYYYMMDD`. A prefix match is wrong:
  `bonito-gnome-` also matches `bonito-gnome-nvidia-20261217`, a tag of
  another cell, and retention for one cell deleted the media of others.
- Keep the KEEP newest dated tags. Delete the version of each older one.
- Never delete a version that also carries a tag retention does not own:
  the moving cell tag `<TAG>` (the default download), a kept dated tag, or
  any tag of another cell. ghcr.io deletes a version with every tag on it.
- With a deleted image version, delete its cosign referrer versions too:
  the tags `sha256-<hex>` (the cosign v3 referrers fallback index of
  ghcr.io, which has no referrers API) and `sha256-<hex>.sig` / `.att`
  (cosign v2). They are useless without the image and they hold storage.
"""

import json
import re
import sys

USAGE = "usage: retain-tags.py TAG KEEP VERSIONS_JSON"


def flatten(pages):
    """`gh api --paginate --slurp` gives a list of pages; one page is a list of versions."""
    if pages and all(isinstance(page, list) for page in pages):
        return [version for page in pages for version in page]
    return list(pages)


def tags_of(version):
    return list(((version.get("metadata") or {}).get("container") or {}).get("tags") or [])


def plan(tag, keep, versions):
    """The versions to delete, oldest dated tag first."""
    if keep < 1:
        raise ValueError("keep must be at least 1: retention never deletes the newest medium")
    dated = re.compile(rf"^{re.escape(tag)}-(\d{{8}})$")
    owner = {}
    for version in versions:
        for name in tags_of(version):
            if dated.match(name):
                owner[name] = version
    ordered = sorted(owner, key=lambda name: dated.match(name).group(1))
    old = set(ordered[: max(0, len(ordered) - keep)])
    out = []
    seen = set()
    for name in ordered:
        if name not in old:
            continue
        version = owner[name]
        if version["id"] in seen:
            continue
        foreign = [t for t in tags_of(version) if t not in old]
        if foreign:
            print(
                f"retain-tags: keep version {version['id']} of {name}: it also carries {foreign}",
                file=sys.stderr,
            )
            continue
        seen.add(version["id"])
        out.append({"id": version["id"], "tags": tags_of(version)})
        digest = str(version.get("name") or "")
        if not digest.startswith("sha256:"):
            continue
        referrer = "sha256-" + digest.removeprefix("sha256:")
        for other in versions:
            if other["id"] in seen:
                continue
            other_tags = tags_of(other)
            if other_tags and all(t == referrer or t.startswith(referrer + ".") for t in other_tags):
                seen.add(other["id"])
                out.append({"id": other["id"], "tags": other_tags})
    return out


def main(argv):
    if len(argv) != 4:
        print(USAGE, file=sys.stderr)
        return 2
    tag, keep, path = argv[1], int(argv[2]), argv[3]
    with open(path, encoding="utf-8") as handle:
        versions = flatten(json.load(handle))
    for row in plan(tag, keep, versions):
        print(json.dumps(row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
