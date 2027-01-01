"""An installer image carries the receipt that tacklebox write-medium checks.

tacklebox write-medium (internal/medium/cosign.go) refuses an installer
image unless the manifest annotation org.tunaos.installer.receipt-sha256
equals receiptDigest in a signed attestation of predicate type
https://tunaos.dev/installer/receipt/v1. Escape Hatch refused the first
Brussels image with "no attestation bundle among N referrers".

Falsification: drop --receipt from chunk-publish, change a byte of the
receipt after the manifest names it, receipt a lane that failed, or drop
the cosign attest from the publish step, and a test here fails.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / "installer-medium/publish/chunk-publish.py"
RECEIPT = ROOT / "installer-medium/publish/qualification-receipt.py"
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"

spec = importlib.util.spec_from_file_location("medium_chunk_publish", PUBLISH)
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


def run(*args, env=None):
    return subprocess.run(["python3", "-I", *map(str, args)], capture_output=True, text=True,
                          check=False, env=env)


def published(tmp_path, code=0):
    work = tmp_path / "work"
    (work / "e2e" / "evidence").mkdir(parents=True)
    (work / "medium.iso").write_bytes(bytes(range(256)) * 4000)
    (work / "e2e" / "evidence" / "results.json").write_text('{"passed": true}\n')
    (work / "e2e" / "evidence" / "uefi-stages.json").write_text(json.dumps(
        {"boot": "uefi", "code": code, "stages": [{"id": "install", "status": "pass"}]}))
    env = dict(os.environ, CELL="albacore:gnome", CANDIDATE="ghcr.io/tuna-os/albacore:gnome",
               GITHUB_REPOSITORY="tuna-os/brussels", GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1")
    made = run(RECEIPT, work, env=env)
    if code != 0:
        return made
    assert made.returncode == 0, made.stderr
    receipt = work / "qualification-receipt.json"
    receipt.write_text(made.stdout)
    pushed = run(PUBLISH, "albacore:gnome", work / "medium.iso", work / "layout",
                 f"--receipt={receipt}")
    assert pushed.returncode == 0, pushed.stderr
    return work, receipt, pushed.stdout.strip()


def test_contract_names_match_tacklebox():
    assert publish.RECEIPT_ANNOTATION == "org.tunaos.installer.receipt-sha256"
    assert publish.RECEIPT_PREDICATE_TYPE == "https://tunaos.dev/installer/receipt/v1"


def test_manifest_annotation_equals_predicate_receipt_digest(tmp_path):
    work, receipt, manifest_digest = published(tmp_path)
    blob = work / "layout" / "blobs" / "sha256" / manifest_digest.removeprefix("sha256:")
    annotations = json.loads(blob.read_text())["annotations"]
    want = "sha256:" + hashlib.sha256(receipt.read_bytes()).hexdigest()
    assert annotations[publish.RECEIPT_ANNOTATION] == want
    made = run(RECEIPT, work, "--predicate", receipt)
    assert made.returncode == 0, made.stderr
    predicate = json.loads(made.stdout)
    assert predicate["receiptDigest"] == want
    medium = hashlib.sha256((work / "medium.iso").read_bytes()).hexdigest()
    assert predicate["receipt"]["medium"]["sha256"] == "sha256:" + medium
    assert predicate["receipt"]["cell"] == "albacore:gnome"
    assert set(predicate["receipt"]["evidence"]) == {"results.json", "uefi-stages.json"}
    assert predicate["receipt"]["lanes"] == {"uefi": [{"id": "install", "status": "pass"}]}


def test_publish_logs_the_pin_of_the_manifest_it_wrote(tmp_path):
    """Escape Hatch pins these values; the run log is where they are read."""
    work, receipt, manifest_digest = published(tmp_path)
    made = run(PUBLISH, "albacore:gnome", work / "medium.iso", work / "again", f"--receipt={receipt}")
    assert made.returncode == 0, made.stderr
    assert made.stdout.strip() == manifest_digest  # CI captures stdout as the digest
    lines = [x for x in made.stderr.splitlines() if x.startswith("installer-pin: ")]
    assert len(lines) == 1
    raw = (work / "medium.iso").read_bytes()
    manifest = json.loads((work / "again/blobs/sha256" / manifest_digest.removeprefix("sha256:")).read_text())
    assert json.loads(lines[0].removeprefix("installer-pin: ")) == {
        "manifestDigest": manifest_digest,
        "sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "sizeBytes": len(raw),
        "receiptDigest": manifest["annotations"][publish.RECEIPT_ANNOTATION],
        "compressedSize": sum({x["digest"]: x["size"] for x in manifest["layers"]}.values()),
    }


def test_receipt_refuses_two_records_of_one_lane(tmp_path):
    work, _, _ = published(tmp_path)
    (work / "e2e" / "evidence" / "stale-stages.json").write_text(
        (work / "e2e" / "evidence" / "uefi-stages.json").read_text())
    made = run(RECEIPT, work, env=dict(os.environ, CELL="albacore:gnome"))
    assert made.returncode != 0
    assert "two stage records for boot lane uefi" in made.stderr


def test_chunk_publish_refuses_an_empty_receipt_path(tmp_path):
    iso = tmp_path / "medium.iso"
    iso.write_bytes(b"\0" * 4096)
    made = run(PUBLISH, "albacore:gnome", iso, tmp_path / "layout", "--receipt=")
    assert made.returncode != 0
    assert "--receipt=FILE" in made.stderr


def test_receipt_refuses_a_lane_that_did_not_pass(tmp_path):
    made = published(tmp_path, code=3)
    assert made.returncode != 0
    assert "uefi-stages.json did not pass" in made.stderr


def test_predicate_refuses_a_receipt_the_manifest_does_not_name(tmp_path):
    work, receipt, _ = published(tmp_path)
    receipt.write_text(receipt.read_text().replace("albacore:gnome", "albacore:kde"))
    made = run(RECEIPT, work, "--predicate", receipt)
    assert made.returncode != 0
    assert publish.RECEIPT_ANNOTATION in made.stderr


def test_publish_step_attests_the_receipt_after_signing():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    steps = workflow["jobs"]["e2e"]["steps"]
    script = next(s["run"] for s in steps if s.get("name") == "Publish the installer image by digest")
    assert "--receipt=" in script
    commands = [line.strip() for line in script.splitlines() if not line.strip().startswith("#")]

    def first(prefix):
        return next(i for i, line in enumerate(commands) if line.startswith(prefix))

    sign = first("cosign_retry cosign sign --yes")
    attest = first("cosign_retry cosign attest --yes")
    verify = first("cosign verify-attestation")
    assert sign < attest < verify
    assert f"predicate_type={publish.RECEIPT_PREDICATE_TYPE}" in script
    assert '"cell": "$CELL"' not in script
