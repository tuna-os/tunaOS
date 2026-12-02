"""The Ubuntu Core Desktop publish workflow pushes only a gated build, and signs it.

The build workflow (ubuntu-core-desktop-image.yml) never publishes. This
workflow takes the run id of one of its runs. It publishes only when that run
is a successful dispatch on main whose boot gate step succeeded. It pushes the
kept image as an OCI artifact and signs the pushed digest with cosign. The
owner decided to publish on 2026-12-02 (tunaOS#5130).

Falsification: remove a run check, give the workflow-level token package
write, sign a tag in place of the digest, or add a schedule or push trigger.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ubuntu-core-desktop-publish.yml"
TEXT = WORKFLOW.read_text(encoding="utf-8")
DOC = yaml.safe_load(TEXT)
ON = DOC.get("on", DOC.get(True))
JOB = DOC["jobs"]["publish"]
STEPS = {step.get("name", step.get("uses")): step for step in JOB["steps"]}
ORDER = list(STEPS)


def _run(prefix: str) -> str:
    (name,) = [n for n in STEPS if n.startswith(prefix)]
    return STEPS[name]["run"]


def test_a_person_starts_it_with_a_run_id():
    assert set(ON) == {"workflow_dispatch"}
    assert set(ON["workflow_dispatch"]["inputs"]) == {"run_id"}


def test_only_the_publish_job_may_write_packages():
    assert DOC["permissions"] == {"contents": "read"}
    assert list(DOC["jobs"]) == ["publish"]
    assert JOB["permissions"]["packages"] == "write"
    assert JOB["permissions"]["id-token"] == "write"
    assert "contents" not in JOB["permissions"] or JOB["permissions"]["contents"] == "read"


def test_the_build_run_must_be_a_gated_success_on_main():
    check = _run("Check the build run")
    assert "ubuntu-core-desktop-image.yml" in check
    for needle in ('branch" == main', 'event" == workflow_dispatch', 'conclusion" == success'):
        assert needle in check, needle
    assert re.search(r'startswith\("Boot gate"\)', check), "the gate step is not read"
    assert re.search(r'\$gate" == success', check), "a skipped gate would pass"
    assert "refs/heads/main" in check, "a dispatch from a branch could publish"


def test_the_checksums_are_checked_before_the_push():
    assert "sha256sum -c SHA256SUMS" in _run("Download and check")
    assert ORDER.index(next(n for n in ORDER if n.startswith("Download"))) < ORDER.index(
        next(n for n in ORDER if n.startswith("Push"))
    )


def test_it_signs_and_verifies_the_pushed_digest_not_a_tag():
    sign = _run("Sign and verify")
    assert 'cosign sign --yes "$IMAGE@$DIGEST"' in sign
    assert 'cosign verify "$IMAGE@$DIGEST"' in sign
    assert "ubuntu-core-desktop-publish.yml@refs/heads/main" in sign
    assert ORDER.index(next(n for n in ORDER if n.startswith("Push"))) < ORDER.index(
        next(n for n in ORDER if n.startswith("Sign"))
    )
