"""The #5533 close criterion must be readable from a job conclusion."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "installer-e2e" / "check_proposed_hostname.py"
TUNA_DETECTOR = ROOT / ".github" / "scripts" / "tuna-pr-build-inputs.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "installer-smoke.yml"


def _report(value, classification):
    return {"value": value, "classification": classification, "variant": "marlin"}


def _leg(directory, flavor, variant="marlin"):
    leg = directory / f"installer-smoke-{variant}-{flavor}"
    leg.mkdir(parents=True)
    return leg


def _write(leg, proposed, flavor="pantheon"):
    (leg / f"walkthrough-{flavor}.json").write_text(
        json.dumps({"flavor": flavor, "proposed_hostname": proposed}), encoding="utf-8")


def _matrix(*cells):
    legs = [dict(zip(("variant", "flavor"), cell.split(":"), strict=True)) for cell in cells]
    return json.dumps({"include": legs})


def _run(directory, *cells):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(directory), _matrix(*cells or ["marlin:pantheon"])],
        capture_output=True, text=True, check=False)


def _errors(result):
    return [ln for ln in result.stdout.splitlines() if ln.startswith("::error::")]


def test_branded_passes(tmp_path):
    _write(_leg(tmp_path, "gnome"), _report("marlin", "branded"), "gnome")
    _write(_leg(tmp_path, "pantheon"), _report("marlin-a1b2", "branded"))
    result = _run(tmp_path, "marlin:gnome", "marlin:pantheon")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "marlin-a1b2" in result.stdout
    assert not _errors(result)


def test_a_lone_artifact_has_no_directory_of_its_own(tmp_path):
    """download-artifact v8 extracts a single pattern match straight into `path`."""
    _write(tmp_path, _report("marlin-a1b2", "branded"))
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


def test_unbranded_fails_and_names_the_value(tmp_path):
    _write(_leg(tmp_path, "pantheon"), _report("tunaos-countme-disab-d3f9", "not-branded"))
    result = _run(tmp_path)
    assert result.returncode == 1
    [error] = _errors(result)
    assert "tunaos-countme-disab-d3f9" in error
    assert "not measured" not in error


def test_null_fails_as_not_measured(tmp_path):
    _write(_leg(tmp_path, "pantheon"), None)
    result = _run(tmp_path)
    assert result.returncode == 1
    [error] = _errors(result)
    assert "not measured" in error


@pytest.mark.parametrize("name", ["", "never-created"])
def test_no_json_fails_distinctly(tmp_path, name):
    result = _run(tmp_path / name)
    assert result.returncode == 1
    [error] = _errors(result)
    assert "not measured" not in error
    assert "not-branded" not in error


def test_one_bad_flavor_fails_the_whole_verdict(tmp_path):
    _write(_leg(tmp_path, "pantheon"), _report("marlin-a1b2", "branded"))
    _write(_leg(tmp_path, "gnome"), None, "gnome")
    result = _run(tmp_path, "marlin:gnome", "marlin:pantheon")
    assert result.returncode == 1
    assert "marlin-a1b2" in result.stdout


@pytest.mark.parametrize("artifact", ["log only", "none"])
def test_a_requested_flavor_without_a_report_fails(tmp_path, artifact):
    if artifact == "log only":
        _write(_leg(tmp_path, "gnome"), _report("marlin-a1b2", "branded"), "gnome")
        (_leg(tmp_path, "pantheon") / "serial.log").write_text("boot\n", encoding="utf-8")
    else:
        # The one artifact that was uploaded gets no directory.
        _write(tmp_path, _report("marlin-a1b2", "branded"), "gnome")
    result = _run(tmp_path, "marlin:gnome", "marlin:pantheon")
    assert result.returncode == 1
    [error] = _errors(result)
    assert "marlin:pantheon" in error
    assert "not measured" in error


@pytest.mark.parametrize("lone", [True, False])
def test_a_report_does_not_count_for_another_variant(tmp_path, lone):
    """Two variants write the same file name; one report must not cover both."""
    _write(tmp_path if lone else _leg(tmp_path, "gnome"),
           _report("marlin-a1b2", "branded"), "gnome")
    result = _run(tmp_path, "marlin:gnome", "yellowfin:gnome")
    assert result.returncode == 1
    [error] = _errors(result)
    assert "yellowfin:gnome" in error
    assert "not measured" in error


@pytest.mark.parametrize("matrix", ["", '{"include": []}'])
def test_no_requested_leg_is_not_a_pass(tmp_path, matrix):
    """The matrix output is empty when generate-matrix failed."""
    _write(_leg(tmp_path, "pantheon"), _report("marlin-a1b2", "branded"))
    result = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), matrix],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert len(_errors(result)) == 1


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
    assert "smoke" in job["needs"]
    assert "!cancelled()" in job["if"]
    assert "inputs.require_branded_hostname" in job["if"]
    assert job["permissions"] == {"contents": "read"}
    # gen-matrix-status.py reads a job name with a colon as a matrix cell.
    assert ":" not in job["name"]


def test_the_verdict_knows_every_requested_leg(workflow):
    """The list must be the one the smoke job ran, not a second copy of the default."""
    job = _verdict(workflow)
    step = next(s for s in job["steps"] if SCRIPT.name in str(s.get("run", "")))
    source = "${{ needs.generate-matrix.outputs.matrix }}"
    name = next(key for key, value in step["env"].items() if value == source)
    assert "generate-matrix" in job["needs"]
    assert f'"${{{name}}}"' in step["run"]
    assert "${{" not in step["run"]
    assert workflow["jobs"]["smoke"]["strategy"]["matrix"] == (
        "${{ fromJson(needs.generate-matrix.outputs.matrix) }}")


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


def test_the_script_is_no_tuna_image_input():
    """No image runs it. As an image input, its edits would build all 15 Tuna cells."""
    result = subprocess.run(["bash", str(TUNA_DETECTOR), "--variants"],
                            input=f"{SCRIPT.relative_to(ROOT)}\n",
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == []
