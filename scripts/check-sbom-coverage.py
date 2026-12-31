#!/usr/bin/env python3
"""List the published platform images that have no SPDX SBOM attestation.

Reads schemas/build-health-required.json for the targets, and GHCR for the
answer: the platform digest behind each published tag and its :<tag>-testing
candidate, then the sigstore bundles that cosign filed under that digest. A tag
or platform that is not published is counted apart and does not fail the check.
A registry error does.

Presence only: attest-sbom.yml runs `cosign verify-attestation` when it signs.

Usage:
    scripts/check-sbom-coverage.py [--targets PATH] [--json PATH] [--matrix PATH]

--matrix writes the images with no attestation, one per digest, for the backfill
job of attest-sbom.yml.

Exit status: 0 no gap, 1 an image has no attestation, 2 the registry could not
answer for an image.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
import urllib.error
import urllib.request
from functools import cache, partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPDX = "https://spdx.dev/Document"
ACCEPT = (
    "application/vnd.oci.image.index.v1+json,"
    "application/vnd.oci.image.manifest.v1+json,"
    "application/vnd.docker.distribution.manifest.list.v2+json,"
    "application/vnd.docker.distribution.manifest.v2+json"
)


def _get(url: str, headers: dict[str, str]) -> tuple[bytes, str] | None:
    """Body and content digest, or None for 404. Raises when it cannot tell."""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=30
            ) as reply:
                return reply.read(), reply.headers.get("Docker-Content-Digest", "")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code != 429 and error.code < 500 or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 3:
                raise
        time.sleep(2**attempt)
    raise AssertionError("unreachable")


@cache
def _token(registry: str, name: str) -> str:
    reply = _get(f"https://{registry}/token?scope=repository:{name}:pull", {})
    if reply is None:
        raise LookupError(f"no token for {name}")
    return json.loads(reply[0])["token"]


@cache
def manifest(repository: str, reference: str) -> tuple[dict, str] | None:
    registry, name = repository.split("/", 1)
    try:
        token = _token(registry, name)
    except urllib.error.HTTPError as error:
        # GHCR refuses a token for a package that does not exist.
        if error.code in (403, 404):
            return None
        raise
    reply = _get(
        f"https://{registry}/v2/{name}/manifests/{reference}",
        {"Authorization": f"Bearer {token}", "Accept": ACCEPT},
    )
    return None if reply is None else (json.loads(reply[0]), reply[1])


def platform_name(platform: dict) -> str:
    name = f"{platform.get('os')}/{platform.get('architecture')}"
    # arm64 carries variant v8 in some indexes and none in others.
    if platform.get("architecture") == "amd64" and platform.get("variant") not in (None, "v1"):
        name += f"/{platform['variant']}"
    return name


def has_sbom(referrers: dict | None) -> bool:
    return any(
        entry.get("annotations", {}).get("dev.sigstore.bundle.predicateType") == SPDX
        for entry in (referrers or {}).get("manifests", [])
    )


def check(row: dict, suffix: str = "") -> dict:
    repository = row["publication"]["repository"]
    tag = row["publication"]["tag"] + suffix
    platform = row["target"]["platform"]
    result = {"image": f"{repository}:{tag}", "platform": platform}
    try:
        found = manifest(repository, tag)
        if found is None:
            return {**result, "status": "unpublished"}
        index = found[0]
        if "manifests" in index:
            digest = next(
                (
                    entry["digest"]
                    for entry in index["manifests"]
                    if platform_name(entry.get("platform", {})) == platform
                ),
                None,
            )
        else:
            # A single manifest is the image of a tag with one platform.
            digest = found[1] if platform == "linux/amd64" else None
        if not digest:
            return {**result, "status": "unpublished"}
        bundles = manifest(repository, digest.replace(":", "-"))
        status = "attested" if has_sbom(bundles and bundles[0]) else "missing"
        return {**result, "digest": digest, "status": status}
    except Exception as error:  # noqa: BLE001 - an unreadable answer is not a pass
        return {**result, "status": "error", "error": f"{type(error).__name__}: {error}"}


def backfill_matrix(results: list[dict], limit: int = 256) -> list[dict]:
    """One job per digest that has no attestation. A matrix holds 256 jobs."""
    jobs = {}
    for result in results:
        if result["status"] != "missing":
            continue
        repository = result["image"].rsplit(":", 1)[0]
        ref = f"{repository}@{result['digest']}"
        jobs.setdefault(
            ref,
            {
                "ref": ref,
                "name": f"{result['image'].rsplit('/', 1)[1]} {result['platform']}",
                "runner": "ubuntu-24.04-arm"
                if result["platform"] == "linux/arm64"
                else "ubuntu-24.04",
            },
        )
    return list(jobs.values())[:limit]


def report(results: list[dict]) -> str:
    by = {
        status: [r for r in results if r["status"] == status]
        for status in ("attested", "missing", "unpublished", "error")
    }
    published = len(results) - len(by["unpublished"]) - len(by["error"])
    lines = [
        "### SBOM coverage",
        "",
        f"{len(by['attested'])} of {published} published platform images have an SPDX attestation.",
    ]
    if by["unpublished"]:
        lines.append(
            f"{len(by['unpublished'])} tags or platforms are not published, so not counted."
        )
    for status, title in (("missing", "No attestation"), ("error", "Registry gave no answer")):
        if by[status]:
            lines += ["", f"#### {title} ({len(by[status])})", ""]
            lines += [
                f"- `{r['image']}` {r['platform']} {r.get('digest', r.get('error', ''))}".rstrip()
                for r in by[status]
            ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--targets", type=Path, default=ROOT / "schemas/build-health-required.json")
    parser.add_argument("--json", type=Path, help="also write one record per target")
    parser.add_argument("--matrix", type=Path, help="also write the backfill job matrix")
    args = parser.parse_args(argv)

    targets = json.loads(args.targets.read_text())["targets"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = [
            result
            for suffix in ("", "-testing")
            for result in pool.map(partial(check, suffix=suffix), targets)
        ]
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n")
    if args.matrix:
        args.matrix.write_text(json.dumps(backfill_matrix(results)) + "\n")
    print(report(results), end="")
    statuses = {r["status"] for r in results}
    if "error" in statuses or "attested" not in statuses and "missing" not in statuses:
        return 2
    return 1 if "missing" in statuses else 0


if __name__ == "__main__":
    sys.exit(main())
