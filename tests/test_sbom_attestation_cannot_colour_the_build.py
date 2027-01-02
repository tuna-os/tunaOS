"""A Sigstore outage must not decide what colour a nightly is.

`attest_sbom` was already `continue-on-error: true` and already absent from
Promote's `needs:` -- that was #1560's fix and it works. On the 2026-09-02
yellowfin nightly (run 33591594151) every platform of every flavor built,
pushed, signed, manifested and promoted; `base / Promote` succeeded; the one
failing job in thirty was `base / Attest SBOM` against a Rekor that answered
502.

The run still concluded `failure`. `continue-on-error` stops a job from
failing the run it is DEFINED in; across a reusable-workflow boundary the
caller's `uses:` job reports the called workflow's aggregate result, and that
is the conclusion the world reads. Three things read it:

  * `.github/scripts/update-build-status.sh` renders the variant's "Latest
    run" column from it, so the README matrix reported 47/143 built for a
    fleet that had built;
  * `rerun-infra-failures.yml` fires only on a failed run, so every one of
    these nights entered the recovery path;
  * anyone glancing at the Actions tab.

So the attestation now has its own workflow, its own run and its own
conclusion (tuna-os/tunaOS#2282). These tests pin the separation and the two
things that separation is easy to break: the trigger list going stale as
variants are added, and the artifacts it reads across runs expiring before
the re-run that recovers an outage can read them.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
BUILD = WORKFLOWS / "reusable-build-image.yml"
ATTEST = WORKFLOWS / "attest-sbom.yml"
RERUN = WORKFLOWS / "rerun-infra-failures.yml"
VARIANT = "build-variant.yml"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _triggers(doc: dict) -> dict:
    """The `on:` block. PyYAML reads the bare key `on` as the boolean True."""
    on = doc.get("on", doc.get(True, {}))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {k: None for k in on}
    return on or {}


@pytest.fixture(scope="module")
def attest() -> dict:
    return _load(ATTEST)


@pytest.fixture(scope="module")
def build() -> dict:
    return _load(BUILD)


# ── the separation itself ─────────────────────────────────────────────────


def test_the_attestation_is_not_a_job_in_the_build_run(build):
    """Any placement inside the build workflow colours the build's run."""
    assert "attest_sbom" not in build["jobs"], (
        "SBOM attestation is back in the build workflow; continue-on-error "
        "does not stop it deciding the run's conclusion (run 33591594151)"
    )
    for job_name, job in build["jobs"].items():
        for step in job.get("steps") or []:
            assert "cosign attest" not in (step.get("run") or ""), (
                f"{job_name}/{step.get('name')} attests inside the build run"
            )


def test_the_attestation_runs_off_the_build_run(attest):
    """`workflow_run` is what buys it a conclusion of its own."""
    assert "workflow_run" in _triggers(attest), (
        "attest-sbom.yml is not triggered by workflow_run, so it is either "
        "dead or back on the build's clock"
    )


def test_every_variant_nightly_is_attested(attest):
    """The trigger list is hand-written; a new variant must not fall out.

    Nothing fails when a workflow is missing from it -- the variant simply
    stops being attested, quietly, for as long as nobody checks. Derive the
    list from the callers instead of restating it.
    """
    listed = set(_triggers(attest)["workflow_run"]["workflows"])
    missing = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = _load(path) or {}
        if "pull_request" in _triggers(doc):
            # PR images are never published and build-variant.yml disables
            # SBOM generation for pull_request events, so there is nothing to
            # attest from this caller.
            continue
        jobs = doc.get("jobs") or {}
        if not any((j or {}).get("uses", "").endswith(VARIANT) for j in jobs.values()):
            continue
        name = doc.get("name")
        if name not in listed:
            missing.append(f"{path.name} ({name!r})")
    assert not missing, (
        "these workflows build images with SBOMs but are not in "
        f"attest-sbom.yml's workflow_run list, so nothing attests them: {missing}"
    )


def test_a_pull_request_build_is_not_attested(attest):
    """PR builds never publish, so there is no immutable ref to attest."""
    assert "github.event.workflow_run.event != 'pull_request'" in attest["jobs"]["attest"]["if"]


# ── what it reads, and for how long it can read it ────────────────────────


def _build_push_step(build, name):
    return next(
        s for s in build["jobs"]["build_push"]["steps"] if s.get("name") == name
    )


def test_the_image_reference_is_recorded_not_guessed(build):
    """`<image-name>-<tag>-<platform>.txt` cannot be parsed back into a ref.

    Both of the first two fields contain hyphens, so the filename the
    attesting workflow sees splits a dozen ways and only one of them is right.
    It is handed the answer instead.
    """
    step = _build_push_step(build, "Record Attestation Target")
    assert ".ref" in step["run"]
    assert "IMAGE_REGISTRY" in step["run"] and "DIGEST" in step["run"]

    upload = _build_push_step(build, "Upload Output Artifacts")
    assert "*.ref" in upload["with"]["path"], (
        "the ref sidecar is written but never uploaded, so attest-sbom.yml "
        "finds nothing to attest"
    )


def test_recording_the_ref_cannot_cost_the_digest_artifact(build):
    """The reason it is a separate step.

    `Create Job Outputs` writes the digest artifact `Manifest` fans in on.
    Gating that on the SBOM is what cost a whole variant in #1796, so the
    SBOM condition belongs on the new step and nowhere near the old one.
    """
    assert "sbom" not in str(_build_push_step(build, "Create Job Outputs").get("if", "")).lower()
    assert "inputs.sbom" in str(_build_push_step(build, "Record Attestation Target")["if"])


def test_the_digest_artifact_outlives_the_outage_it_has_to_survive(build):
    """One day was fine when only `Manifest`, in the same run, read it.

    attest-sbom.yml reads it from a different run, and the recovery path for a
    transparency-log outage is rerun-infra-failures.yml waiting 45 minutes and
    re-running -- possibly the following morning. An expired artifact turns a
    recoverable outage into a permanently unattested image.
    """
    upload = _build_push_step(build, "Upload Output Artifacts")
    assert int(upload["with"]["retention-days"]) >= 2, (
        "the digest artifacts expire before an overnight re-run could read them"
    )


# ── the recovery path still reaches it ────────────────────────────────────


def test_the_rerun_classifier_can_still_recover_an_outage():
    """Moving the job out of the nightly moved it out of the classifier too.

    `rerun-infra-failures.yml` was the documented recovery for a missed
    attestation. It watches a list of workflows and only acts on runs whose
    own event is unattended -- and an attest run's event is `workflow_run`,
    never `schedule`.
    """
    doc = _load(RERUN)
    assert _load(ATTEST)["name"] in _triggers(doc)["workflow_run"]["workflows"], (
        "attest-sbom.yml is not watched by the infra re-run classifier, so a "
        "Sigstore outage now leaves the SBOM unattested with no recovery"
    )
    condition = doc["jobs"]["classify-and-rerun"]["if"]
    assert "github.event.workflow_run.event == 'workflow_run'" in condition, (
        "the classifier still only accepts `schedule` runs, so it watches "
        "attest-sbom.yml and can never act on it"
    )


# A verified attestation is one JSON line of several megabytes (2.8 MB for
# flounder, run 50796482286).
PAYLOAD_BYTES = 4_000_000


def _run_attest_step(
    attest, tmp_path: Path, verify: str, images: int = 2, tail_stub: str = ""
):
    """Run the real step script against a stub cosign and *images* images."""
    step = next(
        s for s in attest["jobs"]["attest"]["steps"]
        if s.get("name") == "Attest SPDX SBOMs"
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "cosign"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'echo "$1 ${*: -1}" >>"$COSIGN_CALLS"\n'
        '[[ "$1" == verify-attestation ]] || exit 0\n'
        "payload() { printf '{\"payload\":\"'; "
        f"head -c {PAYLOAD_BYTES} /dev/zero | tr '\\0' A; printf '\"}}\\n'; }}\n"
        f"{verify}\n"
    )
    stub.chmod(0o755)
    if tail_stub:
        (bindir / "tail").write_text(tail_stub)
        (bindir / "tail").chmod(0o755)

    for n in range(images):
        stem = f"flavor{n}-linux-amd64"
        digests = tmp_path / "supply-chain/digests" / stem
        sboms = tmp_path / "supply-chain/sboms" / stem
        digests.mkdir(parents=True)
        sboms.mkdir(parents=True)
        (digests / f"{stem}.ref").write_text(f"ghcr.io/x/y@sha256:{n:064d}\n")
        (sboms / f"sbom-{stem}.spdx.json").write_text(json.dumps({
            "spdxVersion": "SPDX-2.3",
            "packages": [{"name": "bash", "SPDXID": "SPDXRef-1"}],
            "relationships": [],
        }))

    script = tmp_path / "step.sh"
    script.write_text(step["run"])
    env = {k: str(v) for k, v in step["env"].items()}
    env.update(
        PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}",
        COSIGN_CALLS=str(tmp_path / "calls"),
        GITHUB_WORKSPACE=str(ROOT),
        GITHUB_WORKFLOW_REF="x/y/.github/workflows/attest-sbom.yml@refs/heads/main",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
        REPO="x/y",
        RUN_ID="1",
        # A Sigstore error gives up at once instead of sleeping.
        SIGN_DEADLINE_MINUTES="0",
    )
    # The runner's own invocation for an unspecified shell on Linux.
    proc = subprocess.run(
        ["bash", "-e", str(script)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    calls = (tmp_path / "calls").read_text().splitlines()
    return proc, calls, (tmp_path / "summary").read_text()


def test_a_verified_payload_never_reaches_the_log(attest, tmp_path):
    """#5964: 90 of 96 runs timed out while the log took in one payload."""
    proc, calls, summary = _run_attest_step(attest, tmp_path, "payload", images=3)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert [c.split()[0] for c in calls] == ["attest", "verify-attestation"] * 3
    assert "- Attested: 3" in summary
    log = proc.stdout + proc.stderr
    assert '"payload"' not in log
    assert len(log) < 10_000, f"{len(log)} bytes logged for three healthy images"


def test_the_outage_marker_the_classifier_greps_for_still_reaches_the_log(
    attest, tmp_path
):
    """The marker survives the size limit, and one outage stops the loop.

    rerun-infra-failures.yml greps the job log for SIGSTORE_OUTAGE. Losing it
    reclassifies an outage as a product failure that is never re-run.
    """
    proc, calls, summary = _run_attest_step(
        attest, tmp_path,
        "payload >&2; "
        "echo 'Post \"https://rekor.sigstore.dev/api\": status 502 Bad Gateway' >&2; "
        "exit 1",
    )
    assert proc.returncode == 1
    assert "SIGSTORE_OUTAGE: verify-attestation" in proc.stderr
    assert "- Skipped after outage: 1" in summary
    assert len(calls) == 2, "the second image was tried during an outage"
    limit = int(next(
        s for s in attest["jobs"]["attest"]["steps"]
        if s.get("name") == "Attest SPDX SBOMs"
    )["env"]["LOG_TAIL_BYTES"])
    assert len(proc.stdout + proc.stderr) < limit + 5_000


def test_a_failed_verification_says_why(attest, tmp_path):
    proc, _, summary = _run_attest_step(
        attest, tmp_path,
        "echo 'Error: none of the expected identities matched' >&2; exit 1",
        images=1,
    )
    assert proc.returncode == 1
    assert "none of the expected identities matched" in proc.stderr
    assert "SIGSTORE_OUTAGE" not in proc.stderr
    assert "- Failed: 1" in summary


def test_one_outage_does_not_cost_a_full_deadline_per_image(attest):
    """The old job handled one flavor; this one handles a whole variant.

    24 refs x 2 cosign calls x a 10m deadline is four hours of red for a log
    that has already said it is down. Once it has, the loop stops asking.
    """
    step = next(
        s for s in attest["jobs"]["attest"]["steps"]
        if s.get("name") == "Attest SPDX SBOMs"
    )
    assert 'outage="yes"' in step["run"]
    assert "ATTEST_BUDGET_MINUTES" in step["env"]
