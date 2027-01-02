#!/usr/bin/env python3
"""Measure how much of what users pull carries the release-key signature (#4695).

SECURITY.md lists three things that must hold before a publish turns on the
device signature policy (build_scripts/bootc/sigpolicy.sh). The first is that
every published consumer tag carries the release-key signature. This script
reads that fact from the registry; it changes nothing and needs no credential.

For each repository in build_scripts/lib/published-repositories.tsv it takes
the consumer tags from tunaos.toml (<tag> for every promoted flavor, plus
<tag>-testing on the canonical repository only), resolves each, and verifies the index digest and
each platform manifest against icefish/keys/tuna-os.pub. The check is the one
icefish/ci/sign-key.sh makes: the legacy .sig attachment, not a sigstore
bundle, because that is what containers/image reads. `-candidate` and
`-signing` tags are never checked; no device follows them.

Each ref is "signed", "unsigned" or "error". An error is a registry or tool
failure (missing tag, timeout, rate limit) and is never reported as unsigned.

Usage:
    verify-release-signatures.py [--repository NAME ...] [--output FILE]
                                 [--summary FILE] [--workers N]

Exit status: 0 when every checked ref is signed, 1 otherwise, 2 on bad input.
Env: SKOPEO and COSIGN name the binaries (tests use fakes).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config  # noqa: E402

NAMESPACE = "ghcr.io/tuna-os"
KEY = ROOT / "icefish/keys/tuna-os.pub"
REPOSITORIES = ROOT / "build_scripts/lib/published-repositories.tsv"
NEVER_CHECKED = ("-candidate", "-signing")
INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
# What cosign prints when the registry answered and no matching signature exists.
UNSIGNED_MARKERS = ("no signatures found", "no matching signatures")
TIMEOUT = 300


def read_repositories(path: Path = REPOSITORIES) -> list[str]:
    lines = [line.strip() for line in path.read_text().splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def consumer_tags(config: dict) -> dict[str, list[str]]:
    """repository -> the tags a device can follow, from the flavors in tunaos.toml.

    Mirrors promotion: tag_suffix is appended to the flavor id, held flavors
    publish no consumer tag, and <tag>-testing exists only on the canonical
    repository (scripts/promote-tags.sh, scripts/promote-stable.py).
    """
    tags: dict[str, set[str]] = {}
    for name, variant in config["variants"].items():
        canonical = variant.get("publish_name", name)
        suffix = variant.get("tag_suffix") or ""
        for flavor in variant.get("flavors", []):
            if not flavor.get("build_image") or flavor.get("promotion_hold"):
                continue
            if flavor["id"].endswith(NEVER_CHECKED):
                continue
            tag = f"{flavor['id']}-{suffix}" if suffix else flavor["id"]
            tags.setdefault(canonical, set()).update({tag, f"{tag}-testing"})
            for alias in variant.get("aliases", []):
                tags.setdefault(alias, set()).add(tag)
    return {repository: sorted(found) for repository, found in tags.items()}


def run(argv: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"timed out after {TIMEOUT}s")
    except OSError as err:
        return subprocess.CompletedProcess(argv, 127, "", str(err))


def first_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:300] if lines else ""


def verify_digest(cosign: str, key: Path, repository_ref: str, digest: str) -> tuple[str, str]:
    """Return (status, detail) for one digest; the form is icefish/ci/sign-key.sh's."""
    result = run([cosign, "verify", "--key", str(key), "--new-bundle-format=false",
                  f"{repository_ref}@{digest}"])
    if result.returncode == 0:
        return "signed", ""
    output = f"{result.stdout}\n{result.stderr}"
    if any(marker in output.lower() for marker in UNSIGNED_MARKERS):
        return "unsigned", first_line(output)
    return "error", first_line(output) or f"cosign exited {result.returncode}"


def check_ref(skopeo: str, cosign: str, key: Path, repository: str, tag: str) -> dict:
    repository_ref = f"{NAMESPACE}/{repository}"
    entry: dict = {"ref": f"{repository_ref}:{tag}", "repository": repository, "tag": tag,
                   "digest": None, "status": "error", "detail": "", "manifests": []}
    result = run([skopeo, "inspect", "--raw", f"docker://{entry['ref']}"])
    if result.returncode != 0:
        entry["detail"] = "registry: " + (first_line(result.stderr) or f"skopeo exited {result.returncode}")
        return entry
    raw = result.stdout.encode()
    try:
        manifest = json.loads(result.stdout)
    except json.JSONDecodeError:
        entry["detail"] = "registry: the manifest is not JSON"
        return entry
    entry["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()

    targets = [("index", entry["digest"])]
    if manifest.get("mediaType") in INDEX_TYPES or "manifests" in manifest:
        for child in manifest.get("manifests", []):
            platform = child.get("platform") or {}
            # Attestation manifests have no platform of their own.
            if platform.get("os") in (None, "unknown") or platform.get("architecture") in (None, "unknown"):
                continue
            label = "/".join(p for p in (platform["os"], platform["architecture"], platform.get("variant")) if p)
            targets.append((label, child["digest"]))
    for label, digest in targets:
        status, detail = verify_digest(cosign, key, repository_ref, digest)
        entry["manifests"].append({"platform": label, "digest": digest, "status": status, "detail": detail})

    statuses = {m["status"] for m in entry["manifests"]}
    entry["status"] = "error" if "error" in statuses else "unsigned" if "unsigned" in statuses else "signed"
    bad = [m for m in entry["manifests"] if m["status"] != "signed"]
    entry["detail"] = "; ".join(f"{m['platform']}: {m['status']} {m['detail']}".strip() for m in bad)
    return entry


def summarize(entries: list[dict]) -> dict:
    counts = {"signed": 0, "unsigned": 0, "error": 0}
    for entry in entries:
        counts[entry["status"]] += 1
    return {"checked": len(entries), **counts}


def render_summary(entries: list[dict]) -> str:
    counts = summarize(entries)
    lines = [
        "### Release-key signatures on published tags",
        "",
        f"Checked {counts['checked']} refs against `icefish/keys/tuna-os.pub`: "
        f"{counts['signed']} signed, {counts['unsigned']} unsigned, {counts['error']} error.",
        "",
    ]
    bad = [e for e in entries if e["status"] != "signed"]
    if bad:
        lines += ["| Ref | Status | Detail |", "|---|---|---|"]
        lines += [f"| `{e['ref']}` | {e['status']} | {e['detail'].replace('|', '/')} |" for e in bad]
    else:
        lines.append("Every checked ref is signed.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repository", action="append", default=[],
                        help="check only this repository (repeatable)")
    parser.add_argument("--output", help="write the JSON report here")
    parser.add_argument("--summary", help="append a Markdown summary here")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    repositories = read_repositories()
    unknown = sorted(set(args.repository) - set(repositories))
    if unknown:
        print(f"error: not in {REPOSITORIES.name}: {', '.join(unknown)}", file=sys.stderr)
        return 2
    selected = args.repository or repositories
    tags = consumer_tags(tunaos_config.load())
    work = [(repository, tag) for repository in selected for tag in tags.get(repository, [])]
    if not work:
        print("error: no consumer tag to check", file=sys.stderr)
        return 2

    skopeo = os.environ.get("SKOPEO", "skopeo")
    cosign = os.environ.get("COSIGN", "cosign")
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        entries = list(pool.map(lambda item: check_ref(skopeo, cosign, KEY, *item), work))

    for entry in entries:
        print(f"{entry['status']:9} {entry['ref']}" + (f"  {entry['detail']}" if entry["detail"] else ""))
    report = {"key": str(KEY.relative_to(ROOT)), "summary": summarize(entries), "refs": entries}
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    if args.summary:
        with open(args.summary, "a") as out:
            out.write(render_summary(entries))
    return 0 if report["summary"]["signed"] == len(entries) else 1


if __name__ == "__main__":
    sys.exit(main())
