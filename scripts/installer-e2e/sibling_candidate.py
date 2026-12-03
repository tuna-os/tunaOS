#!/usr/bin/env python3
"""The stage 7 candidate of a sibling cell: another published digest of its image.

Usage: scripts/installer-e2e/sibling_candidate.py IMAGE BASELINE

IMAGE is the sibling's published reference (ghcr.io/tuna-os/brussels:latest),
BASELINE the digest the medium is built from. Prints the digest of the newest
`nightly-YYYYMMDD` tag that is not BASELINE, or nothing when no such tag
exists.

A sibling has no <flavor>-testing or -candidate tag, and a dispatch or the
nightly grid sends no candidate. Stage 7 then stayed `todo` and the run exited
3 after stages 1-6 passed (brussels:xfce, run 47052226564, tunaOS#5378). Each
sibling publishes a dated tag every night (`skopeo list-tags`:
brussels nightly-20261126 to nightly-20261202, tromso from nightly-20261008),
so stage 7 switches to the previous build and rolls back to the installed one.
"""

import json
import re
import subprocess
import sys

NIGHTLY_RE = re.compile(r"^nightly-(\d{8})$")
# Read at most this many dated tags: one or two match the baseline.
MAX_INSPECT = 5


def skopeo(*args):
    return subprocess.run(
        ["skopeo", *args], capture_output=True, text=True, check=True, timeout=120
    ).stdout


def list_tags(repo):
    return json.loads(skopeo("list-tags", f"docker://{repo}")).get("Tags") or []


def digest_of(ref):
    return skopeo("inspect", "--format", "{{.Digest}}", f"docker://{ref}").strip()


def repository(image):
    """The repository of IMAGE: no tag, no digest."""
    image = image.split("@", 1)[0]
    head, _, last = image.rpartition("/")
    return f"{head}/{last.split(':', 1)[0]}" if head else last.split(":", 1)[0]


def pick(repo, baseline, tags, digest=digest_of):
    """The digest of the newest dated nightly tag of REPO that is not BASELINE, or ""."""
    dated = sorted((t for t in tags if NIGHTLY_RE.match(t)), reverse=True)
    for tag in dated[:MAX_INSPECT]:
        try:
            found = digest(f"{repo}:{tag}")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            continue
        if re.fullmatch(r"sha256:[0-9a-f]{64}", found) and found != baseline:
            return found
    return ""


def main(argv):
    if len(argv) != 3:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    repo, baseline = repository(argv[1]), argv[2]
    print(pick(repo, baseline, list_tags(repo)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
