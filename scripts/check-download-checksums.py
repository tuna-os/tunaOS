#!/usr/bin/env python3
"""Verify pinned binary checksums against the pinned release's published sums.

Several downloads here are pinned twice: a version, and a per-architecture
sha256 of the asset at that version. Renovate maintains the version and cannot
maintain the checksums -- both custom managers in renovate.json capture a
single version line, so a sibling `_sha256` map is outside the match and is
left untouched by a bump.

That is not theoretical. Renovate bumped chezmoi v2.71.0 -> v2.72.0 and left
chezmoi_sha256 on v2.71.0's hashes; the Ubuntu/niri build then downloaded a
v2.72.0 .deb and checked it against a v2.71.0 hash. It fails closed, so no bad
binary ships -- but the build dies, and nothing pointed at the cause.

This script closes the loop: it fetches the checksums.txt published for the
*pinned* version and asserts each pinned hash matches. It catches
  - a version bump that left checksums behind (the Renovate case), and
  - a re-published release whose asset content changed under the same tag.

Run with --fix to rewrite the pinned checksums in place. The workflow
renovate-checksum-pins.yml does that on Renovate's branch.

--bumped-since REF limits --fix to pins whose version differs from REF. A
checksum that changed while the version did not is a re-published release: a
person must look at it, and a bot must not accept it.

--origin also checks the strongest proof that the upstream offers (`Pin.origin`):
a signature or attestation where one exists. A checksum file from the same
release proves only that the download is the published one. --origin needs `gh`
and prints which downloads have nothing better.

Exits non-zero if any pin disagrees. Prints one line per pin either way,
because "which ones are fine" is as useful as "which one broke".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCHES = ("amd64", "arm64")
UUPD_UNITS = ("uupd.service", "uupd.timer", "uupd-manual.service")


@dataclass
class Pin:
    """One pinned download: where its version and checksums live, and which
    published asset each checksum is supposed to be for."""

    name: str
    # File holding the version, and a regex with one group capturing it.
    version_file: str
    version_re: str
    # File holding the checksums, and a regex template per arch. {arch} is
    # substituted; the regex must have exactly one group: the hash itself.
    checksum_file: str
    checksum_re: str
    # {version} is the tag (v1.2.3); {num} is the tag without the leading v.
    checksums_url: str
    asset: str
    # Per-architecture overrides for releases whose filenames are not uniform.
    assets: dict[str, str] = field(default_factory=dict)
    # Most projects publish a text checksum file. GitHub also records digests
    # directly in release metadata for assets without an upstream sums file.
    checksum_format: str = "text"
    # Which architectures this download is pinned per. Most ship one asset per
    # arch; a payload that is the same bytes everywhere (QML, scripts) has a
    # single checksum and uses ("noarch",) so the loop below runs once and the
    # regexes need no {arch}.
    arches: tuple = ARCHES
    versions: dict = field(default_factory=dict)
    # Proof beyond the checksum file, checked by --origin:
    #   "release-attestation": GitHub signed the asset digests of an immutable
    #       release (`gh release verify`).
    #   "provenance": the release workflow signed the asset
    #       (`gh attestation verify`).
    #   "signed-commit": the file is read from a commit with a valid signature.
    #   "": none; the upstream publishes a checksum file and no signature.
    origin: str = ""


PINS = [
    Pin(
        name="remora",
        version_file="build_scripts/install-remora.sh",
        version_re=r'^REMORA_VERSION="(v[^"]+)"',
        checksum_file="build_scripts/install-remora.sh",
        checksum_re=r'^{arch}\) REMORA_SHA256="([0-9a-f]{{64}})"',
        checksums_url="https://github.com/tuna-os/remora/releases/download/{version}/checksums.txt",
        asset="remora-linux-{arch}",
    ),
    Pin(
        name="rpak",
        version_file="build_scripts/install-rpak.sh",
        version_re=r'^RPAK_VERSION="(v[^"]+)"',
        checksum_file="build_scripts/install-rpak.sh",
        checksum_re=r'^{arch}\) RPAK_SHA256="([0-9a-f]{{64}})"',
        checksums_url="https://github.com/flatpark/rpak/releases/download/{version}/SHA256SUMS",
        asset="rpak-linux-{arch}",
    ),
    # Oh My Pi, on the Tuna images only.
    Pin(
        name="omp",
        version_file="build_scripts/desktop/tuna-omp.sh",
        version_re=r'^_TUNA_OMP_VERSION="(v[^"]+)"',
        checksum_file="build_scripts/desktop/tuna-omp.sh",
        checksum_re=r'^\s+{arch}\) OMP_SHA256="([0-9a-f]{{64}})"',
        checksums_url="https://github.com/can1357/oh-my-pi/releases/download/{version}/SHA256SUMS.txt",
        asset="omp-linux-{arch}",
        arches=("x64", "arm64"),
    ),
    Pin(
        name="omp-license",
        version_file="build_scripts/desktop/tuna-omp.sh",
        version_re=r'^_TUNA_OMP_VERSION="(v[^"]+)"',
        checksum_file="build_scripts/desktop/tuna-omp.sh",
        checksum_re=r'^\s+OMP_LICENSE_SHA256="([0-9a-f]{{64}})"',
        checksums_url="https://github.com/can1357/oh-my-pi/releases/download/{version}/SHA256SUMS.txt",
        asset="LICENSE",
        arches=("noarch",),
    ),
    Pin(
        name="uupd",
        version_file="image-versions.yaml",
        version_re=r'^\s+uupd:\s*"(v[^"]+)"',
        checksum_file="image-versions.yaml",
        checksum_re=r'uupd_sha256:(?:[^\n]*\n)+?\s+{arch}:\s*"([0-9a-f]{{64}})"',
        checksums_url="https://github.com/ublue-os/uupd/releases/download/{version}/uupd_{num}_checksums.txt",
        asset="",
        arches=("x86_64", "aarch64"),
        assets={
            "x86_64": "uupd_Linux_x86_64.tar.gz",
            "aarch64": "uupd_Linux_arm64.tar.gz",
        },
    ),
    # The unit files are not in the release, so no checksum is published for
    # them. They are read from the tagged commit, which must have a signature.
    Pin(
        name="uupd-units",
        version_file="image-versions.yaml",
        version_re=r'^\s+uupd:\s*"(v[^"]+)"',
        checksum_file="image-versions.yaml",
        checksum_re=r'uupd_units_sha256:(?:[^\n]*\n)+?\s+{arch}:\s*"([0-9a-f]{{64}})"',
        checksums_url="https://api.github.com/repos/ublue-os/uupd/commits/{version}",
        asset="{arch}",
        arches=UUPD_UNITS,
        checksum_format="signed-commit",
        origin="signed-commit",
    ),
    # Icefish carries its own copy of the uupd and remora pins.
    Pin(
        name="icefish-uupd",
        version_file="icefish/pkgs/uupd.nix",
        version_re=r'^\s+version = "(v[^"]+)"',
        checksum_file="icefish/pkgs/uupd.nix",
        checksum_re=r'^\s+sha256 = "([0-9a-f]{{64}})"',
        checksums_url="https://github.com/ublue-os/uupd/releases/download/{version}/uupd_{num}_checksums.txt",
        asset="uupd_Linux_x86_64.tar.gz",
        arches=("x86_64",),
    ),
    Pin(
        name="icefish-uupd-units",
        version_file="icefish/pkgs/uupd.nix",
        version_re=r'^\s+version = "(v[^"]+)"',
        checksum_file="icefish/pkgs/uupd.nix",
        checksum_re=r'unit "{arch}" "([0-9a-f]{{64}})"',
        checksums_url="https://api.github.com/repos/ublue-os/uupd/commits/{version}",
        asset="{arch}",
        arches=UUPD_UNITS,
        checksum_format="signed-commit",
        origin="signed-commit",
    ),
    Pin(
        name="icefish-remora",
        version_file="icefish/pkgs/remora.nix",
        version_re=r'^\s+version = "(v[^"]+)"',
        checksum_file="icefish/pkgs/remora.nix",
        checksum_re=r'^\s+sha256 = "([0-9a-f]{{64}})"',
        checksums_url="https://github.com/tuna-os/remora/releases/download/{version}/checksums.txt",
        asset="remora-linux-amd64",
        arches=("amd64",),
    ),
    Pin(
        name="rustup",
        version_file="toolchain/Containerfile.debian",
        version_re=r"^ARG RUSTUP_VERSION=(\S+)",
        checksum_file="toolchain/Containerfile.debian",
        checksum_re=r"RUSTUP_ARCH={arch}; RUSTUP_SHA256=([0-9a-f]{{64}})",
        checksums_url="https://static.rust-lang.org/rustup/archive/{version}/{arch}/rustup-init.sha256",
        asset="./rustup-init",
        arches=("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"),
    ),
    Pin(
        name="chezmoi",
        version_file="image-versions.yaml",
        version_re=r'^\s+chezmoi:\s*"(v[^"]+)"',
        checksum_file="image-versions.yaml",
        checksum_re=r'^\s+{arch}:\s*"([0-9a-f]{{64}})"',
        origin="release-attestation",
        checksums_url="https://github.com/twpayne/chezmoi/releases/download/{version}/chezmoi_{num}_checksums.txt",
        asset="chezmoi_{num}_linux_{arch}.deb",
    ),
    Pin(
        name="bootc-installer",
        version_file="image-versions.yaml",
        version_re=r'^\s+bootc_installer:\s*"(v[^"]+)"',
        checksum_file="image-versions.yaml",
        checksum_re=r'bootc_installer_sha256:(?:[^\n]*\n)+?\s+{arch}:\s*"([0-9a-f]{{64}})"',
        checksums_url="https://api.github.com/repos/tuna-os/installer/releases/tags/{version}",
        asset="",
        arches=("x86_64", "aarch64"),
        assets={
            "x86_64": "org.bootcinstaller.Installer.flatpak",
            "aarch64": "org.bootcinstaller.Installer-aarch64.flatpak",
        },
        checksum_format="github-release-json",
        origin="provenance",
    ),
    # The DMS QML payload, consumed by build_scripts/install-dms-qml-fallback.sh
    # on every EL10 niri image. Added after its pinned checksum turned out to
    # have never matched the asset: the only caller was the legacy niri.sh,
    # which the manifest build path does not source, so nothing downloaded the
    # tarball and nothing compared the hash. The first build that ran the
    # fallback failed closed on it (yellowfin:niri, run 34602178178).
    #
    # A checksum no build verifies and no checker covers is not a pin, it is a
    # comment. This entry is the half that would have caught it without waiting
    # for a build: the schedule re-checks it nightly, so a release re-published
    # under the same tag is caught the same way it is for remora and chezmoi.
    #
    # One asset for every architecture -- the payload is QML plus a shell
    # script -- hence arches=("noarch",) and no {arch} in the patterns below.
    Pin(
        name="dms-qml",
        version_file="image-versions.yaml",
        version_re=r'^\s+dms_qml:\s*"(v[^"]+)"',
        checksum_file="image-versions.yaml",
        checksum_re=r'^\s+dms_qml_sha256:\s*"([0-9a-f]{{64}})"',
        checksums_url="https://github.com/AvengeMedia/DankMaterialShell/releases/download/{version}/dms-qml.tar.gz.sha256",
        asset="dms-qml.tar.gz",
        arches=("noarch",),
    ),
]


def read(path: str) -> str:
    return (REPO_ROOT / path).read_text()


def version_at(pin: Pin, ref: str) -> str | None:
    """The version that git revision `ref` pins; None when it has no such pin."""
    shown = subprocess.run(
        ["git", "show", f"{ref}:{pin.version_file}"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )
    m = re.search(pin.version_re, shown.stdout, re.MULTILINE)
    return m.group(1) if shown.returncode == 0 and m else None


def find_version(pin: Pin) -> str:
    m = re.search(pin.version_re, read(pin.version_file), re.MULTILINE)
    if not m:
        sys.exit(f"::error::could not find {pin.name}'s version in {pin.version_file}")
    return m.group(1)


def find_checksum(pin: Pin, arch: str) -> tuple[str, str]:
    """Return (regex-used, pinned-hash) for one architecture."""
    pattern = pin.checksum_re.format(arch=arch)
    m = re.search(pattern, read(pin.checksum_file), re.MULTILINE)
    if not m:
        sys.exit(f"::error::could not find {pin.name}'s {arch} checksum in {pin.checksum_file}")
    return pattern, m.group(1)


def fetch(pin: Pin, version: str, url: str) -> bytes:
    request = urllib.request.Request(url)
    # api.github.com allows 60 anonymous requests an hour per IP, and hosted
    # runners share IPs, so an unauthenticated call fails with 403 for reasons
    # unrelated to the pin (tunaOS#4481). Send the token only to the API host;
    # release-download URLs redirect to a CDN that must not receive it.
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        sys.exit(
            f"::error::{pin.name} {version}: cannot fetch {url} ({exc.code}). "
            "Either the version pin names a release that does not exist, or the "
            "release did not publish checksum metadata."
        )
    except urllib.error.URLError as exc:
        sys.exit(f"::error::{pin.name} {version}: cannot reach {url} ({exc.reason})")


def fetch_published(pin: Pin, version: str, arch: str = "") -> dict[str, str]:
    """Map asset filename -> sha256, from the release's published checksums."""
    url = pin.checksums_url.format(version=version, num=version.lstrip("v"), arch=arch)
    body = fetch(pin, version, url).decode()

    if pin.checksum_format in ("github-release-json", "signed-commit"):
        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            sys.exit(f"::error::{pin.name} {version}: invalid release metadata: {exc}")
    if pin.checksum_format == "signed-commit":
        if data["commit"]["verification"]["verified"] is not True:
            sys.exit(f"::error::{pin.name} {version}: the tagged commit has no valid signature")
        repo = pin.checksums_url.split("/repos/")[1].split("/commits/")[0]
        raw = f"https://raw.githubusercontent.com/{repo}/{data['sha']}/{pin.asset.format(arch=arch)}"
        return {pin.asset.format(arch=arch): hashlib.sha256(fetch(pin, version, raw)).hexdigest()}
    if pin.checksum_format == "github-release-json":
        return {
            asset["name"]: asset["digest"].removeprefix("sha256:")
            for asset in data.get("assets", [])
            if re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or "")
        }

    sums = {}
    for line in body.splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1].lstrip("*")] = parts[0]
    return sums


def gh(*args: str) -> str:
    """Output of a `gh` verification command; raises when it refuses."""
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def origin_error(pin: Pin, version: str, asset: str, digest: str) -> str | None:
    """Why the upstream's signature does not cover `digest`; None when it does.

    "signed-commit" needs nothing here: fetch_published refuses such a commit.
    """
    if pin.origin not in ("release-attestation", "provenance"):
        return None
    repo = re.search(r"github\.com/(?:repos/)?([^/]+/[^/]+)/", pin.checksums_url).group(1)
    try:
        if pin.origin == "release-attestation":
            verified = json.loads(gh("release", "verify", version, "--repo", repo, "--format", "json"))
            subjects = verified["verificationResult"]["statement"]["subject"]
            signed = {s.get("name"): s["digest"].get("sha256") for s in subjects}
            return None if signed.get(asset) == digest else f"the signed release has a different {asset}"
        with tempfile.TemporaryDirectory() as tmp:
            gh("release", "download", version, "--repo", repo, "--pattern", asset, "--dir", tmp)
            file = Path(tmp) / asset
            if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
                return f"the download of {asset} has a different checksum"
            gh("attestation", "verify", str(file), "--repo", repo)
    except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as exc:
        return f"{pin.origin} check failed: {(getattr(exc, 'stderr', None) or str(exc)).strip()}"
    return None


ORIGIN_TEXT = {
    "release-attestation": "GitHub's signature on the immutable release",
    "provenance": "signed build provenance of the release workflow",
    "signed-commit": "read from the signed commit of the tag; no published checksum",
    "": "the publisher's checksum file only; no signature exists",
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--fix",
        action="store_true",
        help="rewrite stale checksums in place instead of only reporting them",
    )
    ap.add_argument("--only", help="check a single pin by name")
    ap.add_argument(
        "--bumped-since", metavar="REF",
        help="with --fix: rewrite only pins whose version differs from this git revision",
    )
    ap.add_argument(
        "--origin", action="store_true",
        help="also verify the upstream's signature or attestation, where one exists",
    )
    args = ap.parse_args()

    failed = 0
    fixed = 0

    for pin in PINS:
        if args.only and pin.name != args.only:
            continue
        version = find_version(pin)
        # One file lists every architecture, unless its URL names one.
        per_arch = "{arch}" in pin.checksums_url or pin.checksum_format == "signed-commit"
        published = {} if per_arch else fetch_published(pin, version)

        for arch in pin.arches:
            if per_arch:
                published = fetch_published(pin, version, arch)
            pattern, pinned = find_checksum(pin, arch)
            asset = pin.assets.get(arch, pin.asset.format(arch=arch, num=version.lstrip("v")))
            want = published.get(asset)
            proof = ""

            if want is None:
                print(f"FAIL {pin.name} {arch}: {version} publishes no asset named {asset}")
                print(
                    f"::error::{pin.name} {arch}: the pinned release {version} has no "
                    f"asset {asset}. The asset naming may have changed upstream."
                )
                failed += 1
                continue

            if args.origin:
                if error := origin_error(pin, version, asset, want):
                    print(f"FAIL {pin.name} {arch}: {version} {asset}")
                    print(f"::error::{pin.name} {arch} {version}: {error}")
                    failed += 1
                    continue
                proof = f" ({ORIGIN_TEXT[pin.origin]})"

            if pinned == want:
                print(f"ok   {pin.name} {arch}: {version} {pinned[:12]}…{proof}")
                continue

            print(f"FAIL {pin.name} {arch}: pinned {pinned[:12]}… but {version} publishes {want[:12]}…")
            if not args.fix:
                print(
                    f"::error::{pin.name} {arch} checksum does not match the pinned "
                    f"version {version}. This is what a version bump that left the "
                    f"checksums behind looks like. Run "
                    f"`python3 scripts/check-download-checksums.py --fix` to correct it."
                )
                failed += 1
                continue

            if args.bumped_since and version_at(pin, args.bumped_since) in (version, None):
                print(
                    f"::error::{pin.name} {arch}: {version} has a new checksum, but the version "
                    f"is not new. The release was published again, or the pin was changed by "
                    f"hand. A person must check it."
                )
                failed += 1
                continue

            path = REPO_ROOT / pin.checksum_file
            text = path.read_text()
            # Replace only the captured hash, leaving surrounding syntax alone,
            # so this works for both the shell case arm and the YAML mapping.
            m = re.search(pattern, text, re.MULTILINE)
            start, end = m.span(1)
            path.write_text(text[:start] + want + text[end:])
            print(f"fix  {pin.name} {arch}: {version} -> {want[:12]}…{proof}")
            fixed += 1

    if fixed:
        print(f"\nrewrote {fixed} checksum(s); re-run without --fix to confirm")
    if failed:
        print(f"\n{failed} checksum pin(s) disagree with their pinned release")
        return 1
    if fixed:
        return 0
    print("\nall checksum pins match their pinned release")
    return 0


if __name__ == "__main__":
    sys.exit(main())
