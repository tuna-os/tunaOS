#!/usr/bin/env python3
"""Drop live-overlay cells whose base image does not publish their platform.

Usage: live-overlay-matrix.sh | live_overlay_platform_filter.py DESTINATION

The matrix offers every platform a flavor declares, but Promote only publishes
the platforms that built: marlin:cosmic, kde, niri and xfce list linux/amd64
alone, so their linux/arm64 rows failed at `podman pull` (run 51807682477).
Such a row is reported as skipped, with the reason, and left out. The workflow
publishes a cell with the platform set that remains.

A row stays when the base index cannot be read, is not an index, or is absent:
the build then fails where the registry problem shows, instead of the cell
vanishing from the run.
"""

from __future__ import annotations

import json
import subprocess
import sys


def published_architectures(ref: str) -> set[str] | None:
    result = subprocess.run(["skopeo", "inspect", "--raw", f"docker://{ref}"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return None
    try:
        manifests = json.loads(result.stdout).get("manifests")
    except (ValueError, AttributeError):
        return None
    if not manifests:
        return None
    # Attestation manifests carry os/architecture "unknown"; only linux counts.
    arches = {
        arch.split("/")[0]
        for m in manifests
        if isinstance(m, dict) and isinstance(m.get("platform"), dict)
        and m["platform"].get("os") == "linux"
        and isinstance(arch := m["platform"].get("architecture"), str) and arch
    }
    return arches or None


def main() -> int:
    destination = sys.argv[1].rstrip("/")
    rows = json.load(sys.stdin)["include"]
    published: dict[str, set[str] | None] = {}
    kept = []
    for row in rows:
        ref = f"{destination}/{row['image']}"
        if ref not in published:
            published[ref] = published_architectures(ref)
        arch = row["platform"].split("/")[1]
        have = published[ref]
        if have is not None and arch not in have:
            print(f"::notice::skipping {row['variant']}:{row['flavor']} [{row['platform']}]: "
                  f"{ref} publishes {', '.join(sorted(have))} only", file=sys.stderr)
            continue
        kept.append(row)
    print(json.dumps({"include": kept}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
