#!/usr/bin/env python3
"""The stage 7 candidate of a sibling cell: a published digest of its image.

Usage: scripts/installer-e2e/sibling_candidate.py IMAGE BASELINE

IMAGE is the sibling's published reference (<registry>/brussels:latest),
BASELINE the digest the medium is built from. Prints the digest of a
`nightly-YYYYMMDD` tag that is NEWER than BASELINE, or else BASELINE itself.
It never prints an older build.

A sibling has no <flavor>-testing or -candidate tag, and a dispatch or the
nightly grid sends no candidate. Stage 7 then stayed `todo` and the run exited
3 after stages 1-6 passed (brussels:xfce, run 47052226564, tunaOS#5378).

An older nightly is a downgrade. Run 47394151031 (brussels:xfce) installed
nightly-20261204 (sha256:ebf1c2c2, bootc 1.17.4, brussels#354) and switched to
nightly-20261202 (sha256:baab9d53, bootc 1.16.7). The two builds differ only
in bootc. The switch ended (rc=0 after 184 s), and the reboot into the older
build stopped in emergency mode (cdrom-7-failed.png). There, the older bootc
reads the state that the newer bootc wrote: bootc 1.17 writes
`composefs.digest=v1-sha512-12:<hex>`, where 1.16.7 wrote `composefs=<hex>`.
An older build can also have the bug that a newer build fixes: 1.16.7 has the
composefs GC self-deadlock of brussels#353.

The installed system never boots the published digest: it boots the medium's
own build of it (sha256:4a10b9d0 in run 47394151031). So a switch to BASELINE
is a real switch, to the image that the first `bootc upgrade` of a user also
gets. A rollback then returns to the installed build.
"""

import json
import re
import subprocess
import sys

NIGHTLY_RE = re.compile(r"^nightly-(\d{8})$")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
# Read at most this many dated tags, newest first: the baseline is the newest
# build, so it is one of the first.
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
    """A digest of REPO for stage 7 that is not older than BASELINE.

    The digest of the newest dated nightly tag that comes after the tag of
    BASELINE, or else BASELINE. A tag counts as newer only when a dated tag of
    BASELINE comes after it in the walk; when no dated tag names BASELINE, the
    age of every tag is unknown, and the pick is BASELINE."""
    if not DIGEST_RE.fullmatch(baseline):
        return ""
    dated = sorted((t for t in tags if NIGHTLY_RE.match(t)), reverse=True)
    newer = ""
    for tag in dated[:MAX_INSPECT]:
        try:
            found = digest(f"{repo}:{tag}")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            continue
        if found == baseline:
            # Every tag after this one is the baseline or older.
            return newer or baseline
        if DIGEST_RE.fullmatch(found) and not newer:
            newer = found
    return baseline


def main(argv):
    if len(argv) != 3:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    repo, baseline = repository(argv[1]), argv[2]
    print(pick(repo, baseline, list_tags(repo)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
