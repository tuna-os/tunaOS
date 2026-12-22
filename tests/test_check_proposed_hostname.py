"""The #5533 close criterion must be readable from a job conclusion."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-proposed-hostname.py"
WORKFLOW = ROOT / ".github" / "workflows" / "installer-smoke.yml"


def _report(value, classification):
    return {"value": value, "classification": classification, "variant": "marlin"}


def _write(directory, proposed, flavor="pantheon"):
    leg = directory / f"installer-smoke-marlin-{flavor}"
    leg.mkdir(parents=True)
    (leg / f"walkthrough-{flavor}.json").write_text(
        json.dumps({"flavor": flavor, "proposed_hostname": proposed}), encoding="utf-8")


def _run(directory):
    return subprocess.run([sys.executable, str(SCRIPT), str(directory)],
                          capture_output=True, text=True, check=False)


def test_branded_passes(tmp_path):
    _write(tmp_path, _report("marlin-a1b2", "branded"))
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "marlin-a1b2" in result.stdout
    assert "::error::" not in result.stdout


def test_unbranded_fails_and_names_the_value(tmp_path):
    _write(tmp_path, _report("tunaos-countme-disab-d3f9", "not-branded"))
    result = _run(tmp_path)
    assert result.returncode == 1
    error = next(ln for ln in result.stdout.splitlines() if ln.startswith("::error::"))
    assert "tunaos-countme-disab-d3f9" in error
    assert "not measured" not in error


def test_null_fails_as_not_measured(tmp_path):
    _write(tmp_path, None)
    result = _run(tmp_path)
    assert result.returncode == 1
    assert "::error::" in result.stdout
    assert "not measured" in result.stdout


@pytest.mark.parametrize("name", ["", "never-created"])
def test_no_json_fails_distinctly(tmp_path, name):
    result = _run(tmp_path / name)
    assert result.returncode == 1
    assert "::error::" in result.stdout
    assert "not measured" not in result.stdout
    assert "not-branded" not in result.stdout


def test_one_bad_flavor_fails_the_whole_verdict(tmp_path):
    _write(tmp_path, _report("marlin-a1b2", "branded"))
    _write(tmp_path, None, flavor="gnome")
    result = _run(tmp_path)
    assert result.returncode == 1
    assert "marlin-a1b2" in result.stdout


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_input_is_opt_in(workflow):
    inputs = workflow.get("on", workflow.get(True))["workflow_dispatch"]["inputs"]
    assert inputs["require_branded_hostname"]["type"] == "boolean"
    assert inputs["require_branded_hostname"]["default"] is False
    assert "pantheon" not in inputs["flavors"]["default"]


def _verdict(workflow):
    return next(job for job in workflow["jobs"].values()
                if any(SCRIPT.name in str(s.get("run", "")) for s in job["steps"]))


def test_the_verdict_job_runs_after_a_red_smoke_leg(workflow):
    job = _verdict(workflow)
    assert job["needs"] == "smoke"
    assert "!cancelled()" in job["if"]
    assert "inputs.require_branded_hostname" in job["if"]
    assert job["permissions"] == {"contents": "read"}
    # gen-matrix-status.py reads a job name with a colon as a matrix cell.
    assert ":" not in job["name"]


def test_the_verdict_keeps_artifacts_apart(workflow):
    download = next(s for s in _verdict(workflow)["steps"]
                    if "download-artifact" in s.get("uses", ""))
    assert download["with"]["pattern"] == "installer-smoke-*"
    assert not download["with"].get("merge-multiple")


def test_a_measurement_run_publishes_no_gallery(workflow):
    condition = workflow["jobs"]["publish-screenshots"]["if"]
    assert "!inputs.require_branded_hostname" in condition


def test_the_smoke_job_accepts_pantheon(workflow):
    step = next(s for s in workflow["jobs"]["smoke"]["steps"]
                if s.get("name", "").startswith("Assert live desktop session"))
    script = step["run"]
    start = script.index('case "${FLAVOR}" in')
    case = script[start:script.index("esac", start) + len("esac")]

    def comps(flavor):
        return subprocess.run(["bash", "-c", case + '\necho "$COMPS"'],
                              env={"FLAVOR": flavor}, capture_output=True, text=True, check=False)

    pantheon = comps("pantheon")
    assert (pantheon.returncode, pantheon.stdout.strip()) == (0, "gala")
    assert comps("no-such-desktop").returncode == 1
