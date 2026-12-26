#!/usr/bin/env python3
"""Bytes an installed Icefish downloads to update, by layer scheme (#5241).

Usage: update_delta.py OLD_TAG NEW_TAG [--image tuna-os/icefish]

To get figures that can be measured again, use dated tags of UTC days that are
over. ci/publish.sh moves <flavor>-<date> on each publish of that day.

"layered" is the published images: the layers of NEW_TAG that OLD_TAG lacks.
"per store path" models nix2container with one layer per store path, from the
same two images: the store paths of NEW_TAG that are new or have changed
content, each gzipped alone, plus the files outside /nix/store (UKI, root
files). A rebuild can change the bytes of a path and keep its name, so content
is compared: names, modes, types, link targets and file bytes. Owners and times
are not, because nix2container normalizes them. It is a model, not a
nix2container build. It reads public images from ghcr.io without a login and
downloads only the layers that differ.
"""

import argparse
import hashlib
import json
import re
import tarfile
import tempfile
import urllib.request
import zlib
from pathlib import Path

REGISTRY = "https://ghcr.io"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"


def store_path(member):
    """The /nix/store entry that holds a tar member, or None."""
    match = re.match(r"^(?:\./|/)?nix/store/([^/]+)", member)
    return match.group(1) if match else None


def changed_layers(old, new):
    """(layers only in the old manifest, layers only in the new one)."""
    before = {layer["digest"] for layer in old["layers"]}
    after = {layer["digest"] for layer in new["layers"]}
    return (
        [layer for layer in old["layers"] if layer["digest"] not in after],
        [layer for layer in new["layers"] if layer["digest"] not in before],
    )


def store_digests(layers):
    """{store path: digest of its content} for the paths in the layer files."""
    paths = {}  # store path -> {member name: what a layer would hold}
    for layer in layers:
        with tarfile.open(layer, "r|*") as tar:
            for member in tar:
                path = store_path(member.name)
                if path is None:
                    continue
                content = hashlib.sha256()
                if member.isreg():
                    data = tar.extractfile(member)
                    while chunk := data.read(1 << 20):
                        content.update(chunk)
                name = member.name.removeprefix(".").lstrip("/")
                paths.setdefault(path, {})[name] = (
                    member.mode,
                    member.type,
                    member.linkname,
                    content.hexdigest(),
                )
    return {
        path: hashlib.sha256(repr(sorted(members.items())).encode()).hexdigest()
        for path, members in paths.items()
    }


def per_path_bytes(old_layers, new_layers):
    """Compressed size of the new content, one gzip stream per store path.

    Both arguments are the layer files that differ: a path in a shared layer
    is in neither, and is not downloaded again.
    """
    have = store_digests(old_layers)
    same = {p for p, digest in store_digests(new_layers).items() if have.get(p) == digest}
    streams = {}  # store path (None: outside the store) -> [size, gzip]
    for layer in new_layers:
        with tarfile.open(layer, "r|*") as tar:
            for member in tar:
                path = store_path(member.name)
                if path in same:
                    continue
                stream = streams.setdefault(path, [0, zlib.compressobj(6, wbits=31)])
                header = member.tobuf(tarfile.PAX_FORMAT)
                stream[0] += len(stream[1].compress(header))
                if member.isreg():
                    data = tar.extractfile(member)
                    while chunk := data.read(1 << 20):
                        stream[0] += len(stream[1].compress(chunk))
                    padding = -member.size % tarfile.BLOCKSIZE
                    stream[0] += len(stream[1].compress(bytes(padding)))
    return sum(size + len(gz.flush()) for size, gz in streams.values())


def fetch(url, headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--image", default="tuna-os/icefish")
    args = parser.parse_args()

    with fetch(f"{REGISTRY}/token?scope=repository:{args.image}:pull", {}) as reply:
        auth = {"Authorization": f"Bearer {json.load(reply)['token']}"}
    manifests = []
    for tag in (args.old, args.new):
        url = f"{REGISTRY}/v2/{args.image}/manifests/{tag}"
        with fetch(url, {**auth, "Accept": MANIFEST}) as reply:
            manifests.append(json.load(reply))
    removed, added = changed_layers(*manifests)

    with tempfile.TemporaryDirectory() as tmp:

        def download(layer):
            path = Path(tmp) / layer["digest"].split(":")[1]
            url = f"{REGISTRY}/v2/{args.image}/blobs/{layer['digest']}"
            with fetch(url, auth) as reply, path.open("wb") as out:
                while chunk := reply.read(1 << 20):
                    out.write(chunk)
            return path

        per_path = per_path_bytes([download(x) for x in removed], [download(x) for x in added])

    total = sum(x["size"] for x in manifests[1]["layers"])
    layered = sum(x["size"] for x in added)
    print(
        f"{args.old} -> {args.new}: image {total / 1e6:.0f} MB, "
        f"layered {layered / 1e6:.0f} MB ({len(added)} layers), "
        f"per store path {per_path / 1e6:.0f} MB"
    )


if __name__ == "__main__":
    main()
