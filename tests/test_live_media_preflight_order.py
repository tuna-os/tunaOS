"""Every published live ISO workflow runs the preflight before it boots or
uploads the ISO (tunaOS#4904). Compares step order, not just presence, and
checks that an upload which runs after a failed step still needs the preflight."""
import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
# workflow -> substring of the first step that consumes the ISO
CASES = {
    "iso-e2e.yml": "iso-e2e.sh",
    "publish-iso-groups.yml": "iso-e2e.sh",
    "live-iso-bootc.yml": "upload-artifact",
    "reusable-build-artifacts.yml": "iso-e2e.sh",
}


def _steps(wf):
    doc = yaml.safe_load((ROOT / ".github/workflows" / wf).read_text())
    for job in doc["jobs"].values():
        yield from job.get("steps", [])


@pytest.mark.parametrize("wf,consumer", CASES.items())
def test_preflight_precedes_consumer(wf, consumer):
    steps = list(_steps(wf))
    text = [(s.get("run", "") + " " + s.get("uses", "")) for s in steps]
    pre = [i for i, t in enumerate(text) if "live-media-preflight.sh" in t and "--iso" in t]
    use = [i for i, t in enumerate(text) if consumer in t]
    assert pre, f"{wf} never runs live-media-preflight.sh --iso"
    assert use, f"{wf} has no step containing {consumer}"
    assert pre[0] < use[0], f"{wf}: preflight must come before {consumer}"


@pytest.mark.parametrize("wf", CASES)
def test_preflight_tools_are_installed_first(wf):
    """The preflight's job installs both tools in an unconditional step before
    it, so the amd64 and arm64 legs of a job both have them."""
    doc = yaml.safe_load((ROOT / ".github/workflows" / wf).read_text())
    job = next(
        j for j in doc["jobs"].values()
        if any("live-media-preflight.sh" in s.get("run", "") for s in j.get("steps", []))
    )
    installed = set()
    for step in job["steps"]:
        run = step.get("run", "")
        if "live-media-preflight.sh" in run:
            break
        if "apt-get install" in run and "if" not in step:
            code = "\n".join(line for line in run.splitlines() if not line.lstrip().startswith("#"))
            installed |= set(re.findall(r"[\w.+-]+", code))
    assert {"xorriso", "squashfs-tools"} <= installed


def _uploads_after_failed_preflight(steps):
    """Names of the ISO uploads that run although the preflight failed or
    did not come first."""
    pre = next(i for i, s in enumerate(steps) if "live-media-preflight.sh" in s.get("run", ""))
    gate = f"steps.{steps[pre].get('id')}.outcome == 'success'"
    bad = []
    for i, step in enumerate(steps):
        path = str(step.get("with", {}).get("path", ""))
        if "upload-artifact" not in step.get("uses", "") or not re.search(r"\.iso\b", path):
            continue
        cond = str(step.get("if", ""))
        # Without a status function GitHub implies success(), so a failed
        # preflight already skips the step.
        overrides = re.search(r"\b(always|failure|cancelled)\(\)", cond)
        required = gate in [c.strip() for c in cond.split("&&")] and "||" not in cond
        if i < pre or (overrides and not required):
            bad.append(step.get("name"))
    return bad


@pytest.mark.parametrize("wf", CASES)
def test_iso_that_fails_preflight_is_not_uploaded(wf):
    assert _uploads_after_failed_preflight(list(_steps(wf))) == []


@pytest.mark.parametrize(
    "cond,ok",
    [
        ("", True),
        ("always() && steps.preflight.outcome == 'success'", True),
        ("always()", False),
        ("!cancelled()", False),
        ("always() || steps.preflight.outcome == 'success'", False),
        ("always() && steps.e2e.outcome == 'success'", False),
    ],
)
def test_upload_condition_check_rejects_ungated_uploads(cond, ok):
    steps = [
        {"id": "preflight", "run": "live-media-preflight.sh --iso x.iso"},
        {"name": "up", "if": cond, "uses": "actions/upload-artifact@v7", "with": {"path": "*.iso"}},
    ]
    assert (_uploads_after_failed_preflight(steps) == []) is ok
