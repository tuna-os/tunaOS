"""The guppy Pantheon image probe measures an image build; it never publishes (#5436).

It runs by hand and, by intent, on pull requests that change the overlay,
Containerfile.gentoo, the Pantheon desktop scripts or the workflow, so that the
measurement runs as PR CI.

Falsification: add any other trigger or pull_request path, a secret, a registry
push or a layer cache to the workflow, or couple the LightDM greeter dump to
verification success, and a test fails.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "guppy-pantheon-image-probe.yml"
RESOLVE_FLAVOR = ROOT / "scripts" / "resolve-flavor.sh"


@pytest.fixture(scope="module")
def doc() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def code() -> str:
    return "\n".join(
        line for line in WORKFLOW.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )


def test_dispatch_and_overlay_pull_requests_trigger_it(doc):
    # PyYAML resolves the bare key `on:` to the boolean True.
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    assert triggers["pull_request"] == {
        "paths": [
            "gentoo-overlay/**",
            "Containerfile.gentoo",
            "build_scripts/desktop/pantheon-*.sh",
            ".github/workflows/guppy-pantheon-image-probe.yml",
        ]
    }


def test_token_is_read_only_and_credentials_are_not_persisted(doc):
    assert doc["permissions"] == {"contents": "read"}
    assert not any("permissions" in job for job in doc["jobs"].values())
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


def test_resolve_flavor_targets_pantheon_on_gentoo():
    """The probe build target resolves regardless of whether the flavor is declared."""
    result = subprocess.run(
        [str(RESOLVE_FLAVOR), "guppy", "pantheon", "1"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert 'CONTAINERFILE="Containerfile.gentoo"' in result.stdout
    assert 'DESKTOP_FLAVOR="pantheon"' in result.stdout


def test_verification_and_greeter_dump_run_independently_after_build(doc):
    (job,) = doc["jobs"].values()
    steps = job["steps"]
    build_idx, build_step = next(
        (i, s) for i, s in enumerate(steps) if "just\" build guppy pantheon" in s.get("run", "")
    )
    build_id = build_step.get("id")
    assert build_id, "build step must set an id so post-build steps can gate on its outcome"

    exp_idx, exp_step = next(
        (i, s) for i, s in enumerate(steps) if "verify-desktop-experience.sh" in s.get("run", "")
    )
    wall_idx, wall_step = next(
        (i, s) for i, s in enumerate(steps) if "verify-desktop-wallpaper.sh" in s.get("run", "")
    )
    greeter_idx, greeter_step = next(
        (i, s) for i, s in enumerate(steps) if "/usr/share/xgreeters" in s.get("run", "")
    )

    assert len({exp_idx, wall_idx, greeter_idx}) == 3, (
        "experience check, wallpaper check, and LightDM greeter dump must be separate steps"
    )
    assert min(exp_idx, wall_idx, greeter_idx) > build_idx

    expected_outcome = f"steps.{build_id}.outcome == 'success'"
    for step in (wall_step, greeter_step):
        cond = step.get("if", "")
        assert "always()" in cond, f"{step.get('name')!r} must still run if an earlier check fails"
        assert expected_outcome in cond, f"{step.get('name')!r} must only run when build succeeded"

    upload = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert "always()" in upload.get("if", "")
