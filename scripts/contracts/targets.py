#!/usr/bin/env python3
"""Print the image targets that docs/build-health.json must report.

The list comes from tunaos.toml. It has each platform that the build matrix
schedules, and each platform that the support policy expects of an enabled
flavor. A platform that a supply problem removes from the schedule thus stays
on the public page as "missing" and does not disappear.

schemas/build-health-required.json is the committed output. tuna-os/docs keeps
a copy of it, and scripts/check-build-health-source.mjs there runs this file, at
this path, on a pinned tunaOS commit. The Worker answers 503 until that copy and
the feed have the same digest, so a new list needs a pull request there too.

Usage:
    scripts/contracts/targets.py [--output PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config

ALMA = {"yellowfin", "albacore"}
# The amd64 build of EL10 and ELN needs x86-64-v3. AlmaLinux has a separate v2 build.
# Measured 2026-12-23 with `rpm -qp --qf '%{OPTFLAGS}'` on bash from each BaseOS:
#   -march=x86-64-v3  AlmaLinux 10 and CentOS Stream 10 (5.2.26-6, 5.2.26-7.el10.x86_64),
#                     Kitten 10 (5.2.26-7.el10.x86_64), ELN (5.3.20-2.eln161.x86_64)
#   -march=x86-64-v2  AlmaLinux 10 (5.2.26-6.el10.x86_64_v2)
#   -march=x86-64     Fedora 43 (5.3.0-2.fc43.x86_64)
V3_VARIANTS = ALMA | {"skipjack", "wahoo"}
CPU_BASELINES = {"linux/amd64": "x86-64", "linux/amd64/v2": "x86-64-v2", "linux/arm64": "armv8-a"}

_spec = importlib.util.spec_from_file_location(
    "gen_platform_coverage", ROOT / "scripts" / "gen-platform-coverage.py")
_platform_coverage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_platform_coverage)


def load_matrix() -> dict:
    return tunaos_config.matrix(tunaos_config.load())


def scheduled_platforms(config: dict) -> dict[str, set[str]]:
    """cell -> the platforms that the build matrix gives it now."""
    return {
        f"{variant['id']}:{flavor['id']}":
            _platform_coverage.flavor_platforms(config, variant, flavor)
        for variant in config["variants"]
        for flavor in variant.get("flavors", [])
        if flavor.get("build_image")
    }


def supported_platforms(variant: str, flavor: str) -> set[str]:
    """The platforms that the support policy expects, scheduled or not."""
    parts = flavor.split("-")
    if "asahi" in parts or "x13s" in parts:
        return {"linux/arm64"}
    if "nvidia" in parts or "t2" in parts:
        return {"linux/amd64"}
    return {"linux/amd64/v2" if variant in ALMA else "linux/amd64", "linux/arm64"}


def hardware_scope(flavor: str) -> str:
    parts = flavor.split("-")
    if "asahi" in parts:
        return "apple-silicon"
    return "apple-t2" if "t2" in parts else "generic"


def coverage_document(config: dict) -> dict:
    variants = {variant["id"]: variant for variant in config["variants"]}
    records = []
    for name, scheduled in sorted(scheduled_platforms(config).items()):
        variant, flavor = name.split(":")
        suffix = variants[variant].get("tag_suffix")
        for platform in sorted(scheduled | supported_platforms(variant, flavor)):
            baseline = CPU_BASELINES[platform]
            if platform == "linux/amd64" and variant in V3_VARIANTS:
                baseline = "x86-64-v3"
            records.append({
                "publication": {
                    "repository": f"ghcr.io/tuna-os/{variants[variant].get('publish_name', variant)}",
                    "tag": f"{flavor}-{suffix}" if suffix else flavor,
                },
                "required": True,
                "target": {
                    "cpuBaseline": baseline,
                    "flavor": flavor,
                    "hardwareScope": hardware_scope(flavor),
                    "platform": platform,
                    "variant": variant,
                },
            })
    encoded = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    return {
        "coverageDigest": "sha256:" + hashlib.sha256(encoded).hexdigest(),
        "kind": "required-targets",
        "schemaVersion": 1,
        "targets": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Print the required build-health targets.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    body = json.dumps(coverage_document(load_matrix()), indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(body, encoding="utf-8")
    else:
        print(body, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
