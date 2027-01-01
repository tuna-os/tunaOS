#!/usr/bin/env python3
"""Report the variants whose base image was built more than --max-days ago.

check-base-image-pins.sh proves that a pin still resolves. A pin also resolves
when upstream stops building the image: centos-bootc:stream10 stayed at the
build of 2026-11-13 for 39 days and Skipjack shipped its packages (tunaOS#6068).

The variants come from tunaos.toml and the build dates from the registry. The
report is Markdown on stdout. An old image is not an error, because no change
in this repository can make upstream build a new one. An image
that cannot be read is listed, never counted as recent. A variant whose build
updates every package of its base counts as old only while its tag has a newer
image. The exit status is 1
only if no image at all can be read: then this check is broken.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACCEPT = ",".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
))
CREATED = "org.opencontainers.image.created"
ATTEMPTS = 3
# The build upgrades the packages of the base, and the kernel comes from the
# archive (Containerfile.ubuntu). Skipjack is not here: its build upgrades the
# packages too, but its kernel and bootloader stay at the versions of the base
# image.
BUILD_UPDATES_BASE = ("grouper", "stingray")


class Registry:
    """Anonymous reads. The token endpoint comes from the registry's 401."""

    def __init__(self):
        self.tokens: dict[tuple[str, str], str] = {}

    def _open(self, request):
        for attempt in range(ATTEMPTS):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return response.headers, response.read()
            except urllib.error.HTTPError as error:
                if error.code < 500 or attempt == ATTEMPTS - 1:
                    raise
            except OSError:
                if attempt == ATTEMPTS - 1:
                    raise
            time.sleep(2 * (attempt + 1))
        raise AssertionError("unreachable")

    def get(self, registry: str, path: str, repo: str):
        host = "registry-1.docker.io" if registry == "docker.io" else registry
        request = urllib.request.Request(f"https://{host}/v2/{repo}/{path}", headers={"Accept": ACCEPT})
        token = self.tokens.get((registry, repo))
        if token:
            # Unredirected: a blob redirect goes to a CDN that must not get it.
            request.add_unredirected_header("Authorization", f"Bearer {token}")
        try:
            return self._open(request)
        except urllib.error.HTTPError as error:
            challenge = dict(re.findall(r'(\w+)="([^"]*)"', error.headers.get("WWW-Authenticate", "")))
            if error.code != 401 or token or not challenge.get("realm", "").startswith("https://"):
                raise
        query = urllib.parse.urlencode({
            "service": challenge.get("service", ""), "scope": f"repository:{repo}:pull"})
        _, body = self._open(urllib.request.Request(f"{challenge['realm']}?{query}"))
        answer = json.loads(body)
        self.tokens[registry, repo] = answer.get("token") or answer["access_token"]
        return self.get(registry, path, repo)


def split_reference(reference: str) -> tuple[str, str, str, str]:
    """(registry, repository, tag, digest); an absent part is empty."""
    name, _, digest = reference.partition("@")
    registry, _, rest = name.partition("/")
    repo, _, tag = rest.partition(":")
    return registry, repo, tag, digest


def build_date(*texts: str | None) -> datetime:
    """The newest of the dates that an image gives for itself.

    No single field is right everywhere: Ubuntu sets the config date to 1970
    and dates the index entry, and Tumbleweed's config date is six months
    older than its label. A label that comes from a parent image is older than
    the image, so the newest date is the build.
    """
    dates = []
    for text in filter(None, texts):
        try:
            date = datetime.fromisoformat(re.sub(r"\.\d+", "", text).replace("Z", "+00:00"))
        except ValueError:
            continue
        # Reproducible builds set 0001-01-01 or 1970-01-01. That is no date.
        if date.year >= 2000 and date.tzinfo:
            dates.append(date)
    if not dates:
        raise ValueError("the image gives no build date")
    return max(dates)


def created(registry_client, registry: str, repo: str, reference: str, architectures: set[str]) -> datetime:
    """The build date of the oldest image that the variant uses."""
    _, body = registry_client.get(registry, f"manifests/{reference}", repo)
    document = json.loads(body)
    images = [(document, {})]
    if "manifests" in document:
        entries = {}
        for entry in document["manifests"]:
            platform = entry.get("platform", {})
            if platform.get("os") == "linux" and platform.get("architecture") in architectures:
                # An index can hold amd64 and amd64/v2; the first is the plain one.
                entries.setdefault(platform["architecture"], entry)
        if missing := architectures - entries.keys():
            raise ValueError(f"no image for {', '.join(sorted(missing))}")
        images = [(json.loads(registry_client.get(registry, f"manifests/{entry['digest']}", repo)[1]),
                   entry.get("annotations") or {}) for entry in entries.values()]
    dates = []
    for manifest, annotations in images:
        _, body = registry_client.get(registry, f"blobs/{manifest['config']['digest']}", repo)
        config = json.loads(body)
        labels = (config.get("config") or {}).get("Labels") or {}
        dates.append(build_date(config.get("created"), labels.get(CREATED), annotations.get(CREATED)))
    return min(dates)


def measure(variants: dict, registry_client, now: datetime) -> list[dict]:
    rows = []
    for name, variant in variants.items():
        registry, repo, tag, digest = split_reference(variant["base_image"])
        architectures = {platform.split("/")[1] for platform in variant["platforms"]}
        row = {"variant": name, "image": f"{registry}/{repo}:{tag}", "note": ""}
        rows.append(row)
        try:
            date = created(registry_client, registry, repo, digest or tag, architectures)
            row.update(date=date.date().isoformat(), days=(now - date).days)
            if not digest:
                row["note"] = "not pinned; this is the tag's image"
                continue
            headers, _ = registry_client.get(registry, f"manifests/{tag}", repo)
            current = headers.get("Docker-Content-Digest", "")
            if current == digest:
                row["note"] = "the pin is the newest image of the tag"
                row["newest"] = True
            elif current:
                newest = created(registry_client, registry, repo, tag, architectures)
                row["note"] = f"the tag has an image of {newest.date().isoformat()}"
        except (OSError, ValueError, KeyError) as error:
            row["note"] = f"not read: {error}"
    return rows


def table(rows: list[dict]) -> list[str]:
    lines = ["| Variant | Base image | Built | Age in days | Pin |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['variant']} | `{row['image']}` | {row.get('date', 'unknown')} "
                     f"| {row.get('days', 'unknown')} | {row['note'].replace('|', '/')} |")
    return lines


def report(rows: list[dict], max_days: int) -> tuple[str, list[dict], list[dict]]:
    unknown = [row for row in rows if "days" not in row]
    over = sorted((row for row in rows if row.get("days", 0) > max_days), key=lambda row: -row["days"])
    updated = [row for row in over if row["variant"] in BUILD_UPDATES_BASE and row.get("newest")]
    old = [row for row in over if row not in updated]
    recent = [row for row in rows if row not in unknown and row not in over]
    lines = []
    if old:
        lines += [(f"These base images are more than {max_days} days old. A variant ships the packages of "
                   "its base image, unless its build updates them."), "", *table(old), "",
                  "- **The tag has a newer image:** update the pin.",
                  ("- **The pin is the newest image:** upstream has no newer one. Check that the "
                   "variant's build updates the packages, and ask upstream.")]
        if any(row["variant"] == "skipjack" for row in old):
            lines.append("- **Skipjack:** its build updates the packages, but not the kernel, GRUB, shim, "
                         "the SELinux policy or the packages that need a newer libselinux. The kernel comes "
                         "from the base image, so the variant stays in this list until the pin moves to a "
                         "newer image.")
        lines.append("")
    if updated:
        lines += [(f"These base images are also more than {max_days} days old, but each pin is the newest "
                   "image of its tag and the build updates the packages, the kernel included. They do not "
                   "count as old:"), "", *table(updated), ""]
    if unknown:
        lines += ["The age of these images is not known:", "", *table(unknown), ""]
    lines += [f"Images of {max_days} days or less:", "", *table(recent)] if recent else []
    return "\n".join(lines) + "\n", old, unknown


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=ROOT / "tunaos.toml")
    parser.add_argument("--max-days", type=int, default=14)
    args = parser.parse_args()
    variants = tomllib.loads(args.config.read_text(encoding="utf-8"))["variants"]
    rows = measure(variants, Registry(), datetime.now(timezone.utc))
    text, old, unknown = report(rows, args.max_days)
    print(text, end="")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print(f"old={len(old)}\nunknown={len(unknown)}", file=stream)
    if len(unknown) == len(rows):
        print("ERROR: no base image could be read; this check is broken", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
