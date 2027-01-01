"""Variant images carry the release-key signature devices can check (#4695)."""

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
SECRETS = ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD")


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_promote_adds_the_key_signature_to_every_platform():
    jobs = load(WORKFLOWS / "reusable-build-image.yml")["jobs"]
    step = next(s for s in jobs["tag-image"]["steps"] if s.get("name") == "Sign the promoted index")
    for secret in SECRETS:
        assert step["env"][secret] == "${{ secrets.%s }}" % secret
    # --recursive: the device checks the platform manifest it pulls. A comment
    # that names the flag does not count.
    calls = [line.split() for line in step["run"].splitlines()
             if "sign-key.sh" in line and not line.lstrip().startswith("#")]
    assert calls == [["bash", "icefish/ci/sign-key.sh", '"$ref"', "--recursive"]]


def test_only_a_promoted_image_gets_the_key_signature():
    """The key carries no branch name, so a candidate must never get it.

    The Sign job runs for any branch and beside the boot gates. Promote runs
    after the gates, and its callers allow it on the default branch only.
    """
    jobs = load(WORKFLOWS / "reusable-build-image.yml")["jobs"]
    users = [(job, step.get("name")) for job, body in jobs.items() for step in body.get("steps", [])
             if "sign-key.sh" in str(step) or "COSIGN_PRIVATE_KEY" in str(step) or "--key " in str(step)]
    assert users == [("tag-image", "Sign the promoted index")]
    assert not any(secret in str(body.get("env", {})) for body in jobs.values() for secret in SECRETS)

    promote = jobs["tag-image"]
    # No consumer tag moves until the signing step has succeeded.
    names = [step.get("name") for step in promote["steps"]]
    stage, sign, tag = (names.index(name) for name in (
        "Stage the index for signing", "Sign the promoted index", "Pull Image and Apply Tags"))
    assert stage < sign < tag
    for step in (promote["steps"][sign], promote["steps"][tag]):
        assert not step.get("continue-on-error")
    assert "if" not in promote["steps"][tag], "the default success() must gate the tags"
    assert "inputs.promote" in promote["if"]
    for gate in ("sign", "verify_desktop", "verify_boot", "verify_asahi", "verify_hardware"):
        assert gate in promote["needs"]

    for path in WORKFLOWS.glob("*.yml"):
        for name, job in load(path)["jobs"].items():
            if not job.get("uses", "").endswith("/reusable-build-image.yml"):
                continue
            if "COSIGN_PRIVATE_KEY" not in job.get("secrets", {}):
                continue
            # The input defaults to true, so a caller must state the gate.
            assert "github.event.repository.default_branch == github.ref_name" in str(
                job.get("with", {}).get("promote")), (path.name, name)


def test_every_publishing_caller_passes_the_key_down():
    """A secret a caller does not name arrives empty, and the publish fails."""
    callers = 0
    for path in WORKFLOWS.glob("*.yml"):
        if path.name == "tuna-pr-images.yml":  # pull requests only: no key
            continue
        for name, job in load(path)["jobs"].items():
            if not job.get("uses", "").endswith(("/build-variant.yml", "/reusable-build-image.yml")):
                continue
            if job.get("with", {}).get("publish") is False:
                continue
            callers += 1
            for secret in SECRETS:
                assert job.get("secrets", {}).get(secret) == "${{ secrets.%s }}" % secret, (path.name, name)
    assert callers > 10
