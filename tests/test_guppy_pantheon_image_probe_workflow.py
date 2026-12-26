"""The guppy Pantheon image probe measures an image build; it never publishes (#5436).

Falsification: add a trigger, a secret, a registry push or a layer cache to the
workflow, or declare `pantheon` as a guppy flavor, and a test fails.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "guppy-pantheon-image-probe.yml"


@pytest.fixture(scope="module")
def doc() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def code() -> str:
    return "\n".join(
        line for line in WORKFLOW.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )


def test_only_dispatch_triggers_it(doc):
    # PyYAML resolves the bare key `on:` to the boolean True.
    assert set(doc.get("on", doc.get(True))) == {"workflow_dispatch"}


def test_token_is_read_only_and_credentials_are_not_persisted(doc):
    assert doc["permissions"] == {"contents": "read"}
    steps = [s for job in doc["jobs"].values() for s in job["steps"]]
    checkouts = [s for s in steps if s.get("uses", "").startswith("actions/checkout@")]
    assert checkouts
    assert all(s["with"]["persist-credentials"] is False for s in checkouts)


def test_nothing_is_published_or_cached_remotely(code):
    for pattern in (
        r"secrets\.",
        r"github\.token",
        r"podman\s+(login|push)",
        r"docker\s+(login|push)",
        r"skopeo\s+copy",
        r"\bcosign\b",
        r"--cache-from",
        r"--cache-to",
        r"ghcr-login",
    ):
        assert not re.search(pattern, code), pattern


def test_build_skips_rechunk_and_runs_the_pantheon_target(code):
    assert "SKIP_RECHUNK=1" in code
    assert '"$just" build guppy pantheon linux/amd64 1 pantheon' in code


def test_pantheon_is_not_yet_a_declared_guppy_flavor():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
    flavors = config["variants"]["guppy"]["flavors"]
    assert "pantheon" not in [f["id"] for f in flavors]
