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
one of its platforms carries another pin, or none (built before the label
existed). All platforms of that cell stay: the workflow publishes a cell only
with its complete platform set. An overlay that was never published or cannot be
read is reported and left to the weekly full run. When reads fail and not one
overlay can be read, the registry is the problem and this exits 1.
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


def published_pin(destination: str, row: dict, delay: float) -> tuple[str, str]:
    """("read"|"absent"|"error", pin). An overlay without the label has the pin ""."""
    ref = f"docker://{destination}/live-overlay:{row['image'].replace(':', '-')}"
    command = ["skopeo", "inspect", "--config", "--override-os", "linux",
               "--override-arch", ARCHES[row["platform"]][1], ref]
    for attempt in range(3):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode == 0:
            labels = (json.loads(result.stdout).get("config") or {}).get("Labels") or {}
            return "read", labels.get(PIN_LABEL, "")
        if any(answer in result.stderr for answer in ABSENT):
            return "absent", ""
        if attempt < 2:
            time.sleep(delay * (attempt + 1))
    return "error", ""


def stale_rows(rows: list[dict], destination: str, delay: float) -> list[dict]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        published = list(pool.map(lambda row: published_pin(destination, row, delay), rows))
    states = {state for state, _ in published}
    if "error" in states and "read" not in states:
        raise RuntimeError(f"no live overlay under {destination} can be read")
    stale = set()
    for row, (state, pin) in zip(rows, published):
        name = f"{row['variant']}:{row['flavor']} [{row['platform']}]"
        if state != "read":
            reason = "no live overlay is published" if state == "absent" else "cannot read the live overlay"
            print(f"::warning::{name}: {reason}; "
                  "left to the weekly run", file=sys.stderr)
        elif pin != row["installer_pin"]:
            print(f"stale: {name} has {pin or 'no installer pin'}, "
                  f"main pins {row['installer_pin']}", file=sys.stderr)
            stale.add((row["variant"], row["flavor"]))
    return [row for row in rows if (row["variant"], row["flavor"]) in stale]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stale", metavar="DESTINATION",
                        help="keep only cells whose overlay under DESTINATION has another pin")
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
