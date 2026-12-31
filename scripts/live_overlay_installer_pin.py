#!/usr/bin/env python3
"""Add the installer pin to a live-overlay matrix; keep only stale cells on request.

Usage: live-overlay-matrix.sh | live_overlay_installer_pin.py [--stale DESTINATION]

Every row gets `installer_pin`, "<app id>@sha256:<digest>": the installer bytes
image-versions.yaml pins for the row's desktop and architecture. live-overlay.yml
stamps it on the overlay as the label org.tunaos.live-overlay.installer-pin.

The older org.tunaos.live-overlay.installer label cannot serve here. It names
the Flatpak commit made when the build imports the pinned bundle, which differs
from the bundle's own digest, so it does not tell whether a pin has moved.

With --stale, a cell stays in the matrix when the published overlay of at least
one of its platforms has drifted: it carries another pin, or none (built before
the label existed), or its org.tunaos.live-overlay.base-digest is not in the
index the base tag names now (#5888; tacklebox refuses such an overlay). All
platforms of that cell stay: the workflow publishes a cell only with its
complete platform set. An overlay that was never published, or an overlay or
base index that cannot be read, is reported and left to the weekly full run.
When reads fail and not one overlay, or not one base, can be read, the registry
is the problem and this exits 1.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN_LABEL = "org.tunaos.live-overlay.installer-pin"
BASE_LABEL = "org.tunaos.live-overlay.base-digest"
LAYER_SUFFIX = re.compile(r"(-(hwe|nvidia|cachyos|zfs|x13s))+$")
# The same desktop -> app mapping as live-overlay.yml and customize-live.sh.
IMAGE_APPS = {
    "kde": "org.tunaos.InstallerKde",
    "niri": "org.tunaos.InstallerNiri",
    "cosmic": "org.tunaos.InstallerCosmic",
    "xfce": "org.tunaos.InstallerXfce",
}
BUNDLE_APP = "org.bootcinstaller.Installer"
# What a registry says of a tag or repository that does not exist. GHCR answers
# "denied" for a package it does not have.
ABSENT = ("manifest unknown", "name unknown", "denied")
ARCHES = {"linux/amd64": ("x86_64", "amd64"), "linux/arm64": ("aarch64", "arm64")}


def installer_pin(downloads: dict, flavor: str, platform: str) -> str:
    desktop = LAYER_SUFFIX.sub("", flavor)
    arch = ARCHES[platform][0]
    if desktop in IMAGE_APPS:
        app = IMAGE_APPS[desktop]
        digest = downloads["installer_image_digest"][desktop][arch]
    else:
        app = BUNDLE_APP
        digest = "sha256:" + downloads["bootc_installer_sha256"][arch]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"no valid installer pin for {flavor} on {platform}: {digest!r}")
    return f"{app}@{digest}"


def inspect(args: list[str], delay: float) -> tuple[str, dict]:
    """("read"|"absent"|"error", the JSON `skopeo inspect` printed)."""
    for attempt in range(3):
        result = subprocess.run(["skopeo", "inspect", *args], capture_output=True, text=True)
        if result.returncode == 0:
            return "read", json.loads(result.stdout)
        if any(answer in result.stderr for answer in ABSENT):
            return "absent", {}
        if attempt < 2:
            time.sleep(delay * (attempt + 1))
    return "error", {}


def published_labels(destination: str, row: dict, delay: float) -> tuple[str, dict]:
    ref = f"docker://{destination}/live-overlay:{row['image'].replace(':', '-')}"
    state, config = inspect(["--config", "--override-os", "linux",
                             "--override-arch", ARCHES[row["platform"]][1], ref], delay)
    return state, (config.get("config") or {}).get("Labels") or {}


def base_digests(index: dict, platform: str) -> set[str]:
    """The index's manifests for this platform, amd64/v2 included: the same
    membership rule as index_lists_platform_digest in lib/platform-digest.sh."""
    arch = ARCHES[platform][1]
    return {m["digest"] for m in index.get("manifests") or []
            if (m.get("platform") or {}).get("os") == "linux"
            and m["platform"].get("architecture", "").split("/")[0] == arch}


def stale_rows(rows: list[dict], destination: str, delay: float) -> list[dict]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        published = list(pool.map(lambda row: published_labels(destination, row, delay), rows))
        images = sorted({row["image"] for row in rows})
        bases = dict(zip(images, pool.map(
            lambda image: inspect(["--raw", f"docker://{destination}/{image}"], delay), images)))
    for what, answers in (("live overlay", published), ("base image", bases.values())):
        states = {state for state, _ in answers}
        if "error" in states and "read" not in states:
            raise RuntimeError(f"no {what} under {destination} can be read")
    stale = set()
    for row, (state, labels) in zip(rows, published):
        name = f"{row['variant']}:{row['flavor']} [{row['platform']}]"
        if state != "read":
            reason = "no live overlay is published" if state == "absent" else "cannot read the live overlay"
            print(f"::warning::{name}: {reason}; "
                  "left to the weekly run", file=sys.stderr)
            continue
        pin, bound = labels.get(PIN_LABEL, ""), labels.get(BASE_LABEL, "")
        current = base_digests(bases[row["image"]][1], row["platform"])
        if pin != row["installer_pin"]:
            print(f"stale: {name} has {pin or 'no installer pin'}, "
                  f"main pins {row['installer_pin']}", file=sys.stderr)
        elif not current:
            print(f"::warning::{name}: cannot read this platform in the index of "
                  f"{row['image']}; left to the weekly run", file=sys.stderr)
            continue
        elif bound not in current:
            print(f"stale: {name} is bound to {bound or 'no base digest'}, "
                  f"{row['image']} is now {', '.join(sorted(current))}", file=sys.stderr)
        else:
            continue
        stale.add((row["variant"], row["flavor"]))
    return [row for row in rows if (row["variant"], row["flavor"]) in stale]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stale", metavar="DESTINATION",
                        help="keep only cells whose overlay under DESTINATION has drifted")
    parser.add_argument("--versions", type=Path, default=ROOT / "image-versions.yaml")
    parser.add_argument("--retry-delay", type=float, default=10)
    args = parser.parse_args()

    versions = json.loads(subprocess.run(
        ["yq", "-o", "json", str(args.versions)],
        check=True, capture_output=True, text=True).stdout)
    rows = [row | {"installer_pin": installer_pin(versions["downloads"], row["flavor"], row["platform"])}
            for row in json.load(sys.stdin)["include"]]
    if args.stale:
        try:
            rows = stale_rows(rows, args.stale, args.retry_delay)
        except RuntimeError as error:
            print(f"::error::{error}", file=sys.stderr)
            return 1
    print(json.dumps({"include": rows}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
