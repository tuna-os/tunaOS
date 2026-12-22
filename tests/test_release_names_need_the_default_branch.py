"""Only the default branch writes the names users pull.

A manual run of a Build workflow on any branch builds that branch. It may push
`:<flavor>-candidate` and run the gates, which is how a change is tried before
it merges. It must not go on to Promote (the bare `:<flavor>` tag, `-testing`,
the dated tags and the aliases) or upload an ISO to R2: those names are what
installed systems and the download page read, and a branch has had no review.

Promote must also copy the index the gates tested. A copy from the
`-candidate` tag takes whatever that tag names when Promote starts, and any
other run of the same flavor moves it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
BUILD_VARIANT = ROOT / ".github/workflows/build-variant.yml"
REUSABLE = ROOT / ".github/workflows/reusable-build-image.yml"
TEST_WORKFLOW = ROOT / ".github/workflows/test.yml"

# The form the repository already uses for publish jobs
# (weekly-desktop-screenshots.yml, installer-smoke.yml, scorecard.yml). It
# follows a fork's default branch, which a literal refs/heads/main does not.
DEFAULT_BRANCH = "github.event.repository.default_branch == github.ref_name"

# Inputs of the called workflows that make a job write a release name.
RELEASE_INPUTS = ("promote",)


def _jobs(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]


def _release_inputs() -> list[tuple[str, str, str]]:
    found = []
    for job_id, job in _jobs(BUILD_VARIANT).items():
        for name in RELEASE_INPUTS:
            if name in (job.get("with") or {}):
                found.append((job_id, name, str(job["with"][name])))
    return found


def test_the_build_workflow_still_has_release_inputs_to_guard():
    names = {name for _job, name, _value in _release_inputs()}
    assert names == set(RELEASE_INPUTS), names


@pytest.mark.parametrize(
    "job_id,name,value",
    _release_inputs(),
    ids=[f"{job}:{name}" for job, name, _value in _release_inputs()],
)
def test_a_release_input_is_true_only_on_the_default_branch(job_id, name, value):
    assert value.startswith("${{") and value.endswith("}}"), (
        f"{job_id}: `{name}: {value}` is not an expression, so it cannot depend on the branch"
    )
    expression = value[3:-2].strip()
    # The condition must be a top-level `&&` term: inside an `||` it would
    # let the other side publish from a branch.
    depth = 0
    terms, start = [], 0
    for index, char in enumerate(expression):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and expression.startswith("&&", index):
            terms.append(expression[start:index].strip())
            start = index + 2
    terms.append(expression[start:].strip())
    assert "||" not in re.sub(r"\([^()]*\)", "", expression), (
        f"{job_id}: `{name}` has a top-level `||`; every way to make it true must need the default branch"
    )
    assert DEFAULT_BRANCH in terms, (
        f"{job_id}: `{name}: {value}` is true on any branch. "
        f"Add `&& {DEFAULT_BRANCH}`."
    )


def _promote_step() -> dict:
    job = _jobs(REUSABLE)["tag-image"]
    return next(step for step in job["steps"] if step.get("id") == "tag")


def test_promote_copies_the_digest_the_gates_tested():
    step = _promote_step()
    env = step.get("env") or {}
    digest_vars = [
        name for name, value in env.items() if "needs.manifest.outputs.digest" in str(value)
    ]
    assert digest_vars, "Promote does not read the Manifest job's index digest"
    source = re.search(r'^\s*SOURCE_IMAGE="([^"]*)"', step["run"], re.MULTILINE)
    assert source, "Promote no longer sets SOURCE_IMAGE; update this test with the new name"
    assert any(f"@${{{name}}}" in source.group(1) for name in digest_vars), (
        f"Promote copies {source.group(1)}: a tag, which names whatever was pushed last. "
        "Copy <repository>@<the Manifest job's digest>."
    )
    assert "-candidate" not in source.group(1)


def test_asahi_gate_uses_the_manifest_digest():
    image = _jobs(REUSABLE)["verify_asahi"]["with"]["image"]
    assert "format('{0}/{1}@{2}'" in image
    assert "needs.manifest.outputs.digest" in image
    assert "-candidate" not in image


def test_hardware_gate_uses_the_manifest_digest():
    job = _jobs(REUSABLE)["verify_hardware"]
    image_ref = (job.get("env") or {}).get("IMAGE_REF", "")
    assert "format('{0}/{1}@{2}'" in image_ref
    assert "needs.manifest.outputs.digest" in image_ref

    checks = [
        step
        for step in job["steps"]
        if "verify-hardware-overlay.sh" in step.get("run", "")
        or "hardware-overlay-install-smoke.sh" in step.get("run", "")
    ]
    assert len(checks) == 2
    assert all('"${IMAGE_REF}"' in step["run"] for step in checks)
    assert all("-candidate" not in step["run"] for step in checks)


def test_boot_gate_uses_the_manifest_digest():
    job = _jobs(REUSABLE)["verify_boot"]
    assert "manifest" in job["needs"]
    image_ref = (job.get("env") or {}).get("IMAGE_REF", "")
    assert "format('{0}/{1}@{2}'" in image_ref
    assert "needs.manifest.outputs.digest" in image_ref

    # Corral, and the qcow2 build of the virgl path.
    runs = [
        step["run"]
        for step in job["steps"]
        if "corral-boot-gate.sh" in step.get("run", "") or "just qcow2" in step.get("run", "")
    ]
    assert len(runs) == 2
    assert all('"${IMAGE_REF}"' in run for run in runs), runs

    # No step may read the tag another run can move, or shadow IMAGE_REF.
    for step in job["steps"]:
        env = step.get("env") or {}
        assert "IMAGE_REF" not in env, step["name"]
        assert "-candidate" not in f"{env} {step.get('run', '')}", step["name"]


def test_ci_pytest_step_collects_the_tests_tree_once():
    steps = _jobs(TEST_WORKFLOW)["unit-tests"]["steps"]
    step = next(step for step in steps if step.get("name") == "Run pytest tests")
    assert re.search(r"python3 -m pytest .*?\btests/\s+-n auto", step["run"])
    assert "tests/pytest/" not in step["run"]
