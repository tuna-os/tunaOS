"""Variant images carry the release-key signature devices can check (#4695)."""

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
SECRETS = ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD")


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_every_index_sign_step_adds_the_key_signature():
    jobs = load(WORKFLOWS / "reusable-build-image.yml")["jobs"]
    for job, name in (("sign", "Sign images"), ("tag-image", "Sign the promoted index")):
        step = next(s for s in jobs[job]["steps"] if s.get("name") == name)
        for secret in SECRETS:
            assert step["env"][secret] == "${{ secrets.%s }}" % secret
        # --recursive: the device checks the platform manifest it pulls.
        assert 'icefish/ci/sign-key.sh "$' in step["run"]
        assert "--recursive" in step["run"]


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
