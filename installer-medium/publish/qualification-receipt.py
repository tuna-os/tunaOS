#!/usr/bin/env python3
"""Write the qualification receipt of an installer image and its attestation predicate.

Usage: qualification-receipt.py WORK
       qualification-receipt.py WORK --predicate RECEIPT

The first form prints the receipt: the cell, the candidate image, the
sha256 of the medium that the end-to-end test qualified, the stage verdicts
of each boot lane, the sha256 of the evidence files and the run that tested
it. It refuses a lane that did not pass and a run with no lane evidence. chunk-publish.py --receipt=FILE
puts the sha256 of these exact bytes in the manifest.

The second form prints the in-toto predicate that CI attests about the
pushed manifest: receiptDigest is the sha256 of RECEIPT, and the receipt
follows it. It refuses when the manifest in WORK/layout carries another
receipt digest, because tacklebox write-medium compares the two
(internal/medium/cosign.go) and refuses the image when they differ.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

SCHEMA = "https://tunaos.dev/installer/qualification-receipt/v1"
RECEIPT_ANNOTATION = "org.tunaos.installer.receipt-sha256"
USAGE = (
    "usage: qualification-receipt.py WORK\n"
    "       qualification-receipt.py WORK --predicate RECEIPT"
)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def receipt(work):
    medium = work / "medium.iso"
    evidence = {}
    for name, path in (
        ("results.json", work / "e2e" / "evidence" / "results.json"),
        ("comparison.json", work / "comparison.json"),
    ):
        if path.is_file():
            evidence[name] = sha256_file(path)
    lanes = {}
    for path in sorted((work / "e2e" / "evidence").glob("*-stages.json")):
        lane = json.loads(path.read_text())
        if lane.get("code") != 0:
            raise SystemExit(f"qualification-receipt: {path.name} did not pass (code {lane.get('code')})")
        if lane["boot"] in lanes:
            raise SystemExit(f"qualification-receipt: two stage records for boot lane {lane['boot']}")
        lanes[lane["boot"]] = [{"id": s["id"], "status": s["status"]} for s in lane["stages"]]
        evidence[path.name] = sha256_file(path)
    if not lanes:
        raise SystemExit("qualification-receipt: no *-stages.json lane evidence")
    env = os.environ
    return {
        "schema": SCHEMA,
        "cell": env["CELL"],
        "candidate": env.get("CANDIDATE", ""),
        "medium": {"size": medium.stat().st_size, "sha256": sha256_file(medium)},
        "lanes": lanes,
        "evidence": evidence,
        "run": {
            "repository": env.get("GITHUB_REPOSITORY", ""),
            "id": env.get("GITHUB_RUN_ID", ""),
            "attempt": env.get("GITHUB_RUN_ATTEMPT", ""),
            "sha": env.get("GITHUB_SHA", ""),
            "workflow": env.get("WORKFLOW_REF", ""),
        },
    }


def predicate(work, receipt_path):
    raw = Path(receipt_path).read_bytes()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    index = json.loads((work / "layout" / "index.json").read_text())
    manifest_digest = index["manifests"][0]["digest"]
    blob = work / "layout" / "blobs" / "sha256" / manifest_digest.removeprefix("sha256:")
    annotated = json.loads(blob.read_text()).get("annotations", {}).get(RECEIPT_ANNOTATION)
    if annotated != digest:
        raise SystemExit(
            f"qualification-receipt: manifest {RECEIPT_ANNOTATION} is {annotated!r}, receipt is {digest}"
        )
    return {"receiptDigest": digest, "receipt": json.loads(raw)}


def main(argv):
    if len(argv) == 2:
        print(json.dumps(receipt(Path(argv[1])), indent=2, sort_keys=True))
        return 0
    if len(argv) == 4 and argv[2] == "--predicate":
        print(json.dumps(predicate(Path(argv[1]), argv[3]), indent=2, sort_keys=True))
        return 0
    raise SystemExit(USAGE)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
