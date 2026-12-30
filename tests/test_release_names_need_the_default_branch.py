"""Only the default branch writes the names users pull.

A manual run of a Build workflow on any branch builds that branch. It may push
`:<flavor>-candidate` and run the gates, which is how a change is tried before
it merges. It must not go on to Promote (the bare `:<flavor>` tag, `-testing`,
the dated tags and the aliases) or upload an ISO to R2: those names are what
installed systems and the download page read, and a branch has had no review.

Promote must also copy the index the gates tested. A copy from the
`-candidate` tag takes whatever that tag names when Promote starts, and any
other run of the same flavor moves it.

The other workflows that a person can start on any branch and that write a
registry name follow the same rule (GUARDED). The inventory test finds them, so
a new one must carry the guard or a written reason (ALLOWED).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
BUILD_VARIANT = ROOT / ".github/workflows/build-variant.yml"
REUSABLE = ROOT / ".github/workflows/reusable-build-image.yml"
TEST_WORKFLOW = ROOT / ".github/workflows/test.yml"

# The form the repository already uses for publish jobs
# (weekly-desktop-screenshots.yml, installer-smoke.yml, scorecard.yml). It
# follows a fork's default branch, which a literal refs/heads/main does not.
DEFAULT_BRANCH = "github.event.repository.default_branch == github.ref_name"

# Inputs of the called workflows that make a job write a release name.
RELEASE_INPUTS = ("promote",)

# Where each publishing workflow reads the branch: (workflow, job, step, key).
# No step means the job's own `if`; an upper-case key is an `env` name.
GUARDED = (
    ("image-installer.yml", "e2e", None, "PUBLISH"),
    ("promote-stable.yml", "apply", None, "if"),
    ("build-toolchain.yml", "toolchain", "Log in to ghcr.io", "if"),
    ("build-toolchain.yml", "toolchain", "Push OCI artifact", "if"),
    ("build-archlinuxarm-base.yml", "build", "Push to GHCR", "if"),
    ("live-initramfs.yml", "initramfs", None, "if"),
    ("live-overlay.yml", "overlay", None, "if"),
    ("live-overlay.yml", "publish-compatible-index", None, "if"),
)

VIA_BUILD_VARIANT = "calls build-variant.yml, whose promote input has the guard"

# Dispatchable workflows with `packages: write` and no entry in GUARDED.
ALLOWED = {
    "build-albacore.yml": VIA_BUILD_VARIANT,
    "build-bonito.yml": VIA_BUILD_VARIANT,
    "build-bonito-rawhide.yml": VIA_BUILD_VARIANT,
    "build-flavor.yml": VIA_BUILD_VARIANT,
    "build-flounder.yml": VIA_BUILD_VARIANT,
    "build-flounder-sid.yml": VIA_BUILD_VARIANT,
    "build-grouper.yml": VIA_BUILD_VARIANT,
    "build-guppy.yml": VIA_BUILD_VARIANT,
    "build-hummingbird.yml": VIA_BUILD_VARIANT,
    "build-marlin.yml": VIA_BUILD_VARIANT,
    "build-sailfin.yml": VIA_BUILD_VARIANT,
    "build-skipjack.yml": VIA_BUILD_VARIANT,
    "build-stingray.yml": VIA_BUILD_VARIANT,
    "build-wahoo.yml": VIA_BUILD_VARIANT,
    "build-wolffish.yml": VIA_BUILD_VARIANT,
    "build-yellowfin.yml": VIA_BUILD_VARIANT,
    "build-icefish.yml": "the push steps and the niri PUSH variable require refs/heads/main",
    "build-snapper.yml": "the publish job requires refs/heads/main",
    "attest-sbom.yml": "attaches SBOM attestations to digests a build run pushed; it writes no image tag",
}


def _jobs(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]


def _split_top_level(expression: str, operator: str) -> list[str]:
    """The operands of `operator` that are outside every parenthesis."""
    depth = 0
    terms, start = [], 0
    for index, char in enumerate(expression):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and expression.startswith(operator, index):
            terms.append(expression[start:index].strip())
            start = index + len(operator)
    terms.append(expression[start:].strip())
    return terms


def _assert_needs_the_default_branch(value: str, site: str) -> None:
    expression = value.strip()
    if expression.startswith("${{") and expression.endswith("}}"):
        expression = expression[3:-2].strip()
    # The condition must be a top-level `&&` term: inside an `||` it would
    # let the other side publish from a branch.
    assert len(_split_top_level(expression, "||")) == 1, (
        f"{site} has a top-level `||`; every way to make it true must need the default branch"
    )
    assert DEFAULT_BRANCH in _split_top_level(expression, "&&"), (
        f"{site}: `{value}` is true on any branch. Add `&& {DEFAULT_BRANCH}`."
    )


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
    _assert_needs_the_default_branch(value, f"{job_id}: `{name}`")


@pytest.mark.parametrize(
    "workflow,job_id,step_name,key",
    GUARDED,
    ids=[":".join(filter(None, site)) for site in GUARDED],
)
def test_a_publishing_site_runs_only_on_the_default_branch(workflow, job_id, step_name, key):
    node = _jobs(WORKFLOWS / workflow)[job_id]
    if step_name:
        node = next(step for step in node["steps"] if step.get("name") == step_name)
    value = node.get("if") if key == "if" else (node.get("env") or {}).get(key)
    site = ":".join(filter(None, (workflow, job_id, step_name, key)))
    assert value, f"{site} has no condition, so it publishes from any branch"
    _assert_needs_the_default_branch(str(value), site)


def _writes_packages(node: dict) -> bool:
    permissions = node.get("permissions")
    if isinstance(permissions, dict):
        return permissions.get("packages") == "write"
    return permissions == "write-all"


def _dispatchable_package_writers() -> set[str]:
    found = set()
    for path in [*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")]:
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        # YAML 1.1 reads the key `on` as the boolean true.
        triggers = workflow.get("on", workflow.get(True))
        if "workflow_dispatch" not in triggers:
            continue
        if any(map(_writes_packages, [workflow, *workflow["jobs"].values()])):
            found.add(path.name)
    return found


def test_every_dispatchable_package_writer_is_guarded_or_has_a_reason():
    writers = _dispatchable_package_writers()
    guarded = {workflow for workflow, *_site in GUARDED}
    missing = writers - guarded - set(ALLOWED)
    assert not missing, (
        f"{sorted(missing)} can write packages from any branch. Add "
        f"`&& {DEFAULT_BRANCH}` to the publish condition and a GUARDED entry, "
        "or an ALLOWED entry with the reason."
    )
    assert not set(ALLOWED) - writers, f"stale ALLOWED entries: {sorted(set(ALLOWED) - writers)}"
    assert not guarded & set(ALLOWED), "a guarded workflow needs no ALLOWED entry"


@pytest.mark.parametrize(
    "workflow", [name for name, reason in ALLOWED.items() if reason == VIA_BUILD_VARIANT]
)
def test_a_build_caller_publishes_only_through_build_variant(workflow):
    parsed = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    writers = [
        job for job in parsed["jobs"].values()
        if _writes_packages(job if "permissions" in job else parsed)
    ]
    assert writers
    for job in writers:
        assert job.get("uses", "").endswith("/.github/workflows/build-variant.yml"), job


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
    # The step body lives in scripts/promote-tags.sh (tunaOS#3061).
    assert step["run"].strip() == "scripts/promote-tags.sh"
    script = (ROOT / "scripts/promote-tags.sh").read_text(encoding="utf-8")
    source = re.search(r'^\s*SOURCE_IMAGE="([^"]*)"', script, re.MULTILINE)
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
    steps = _jobs(TEST_WORKFLOW)["test-suites"]["steps"]
    step = next(step for step in steps if step.get("name") == "Run pytest tests")
    assert re.search(r"python3 -m pytest .*?\btests/\s+-n auto", step["run"])
    assert "tests/pytest/" not in step["run"]
