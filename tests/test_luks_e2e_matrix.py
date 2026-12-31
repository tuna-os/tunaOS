"""Regression tests for the matrix emitted by luks-e2e.yml."""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "luks-e2e.yml"


def generator_script() -> str:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return next(
        step["run"]
        for step in workflow["jobs"]["generate-matrix"]["steps"]
        if step.get("id") == "gen"
    )


def install_yq_shim(directory: Path) -> None:
    """The workflow only needs ``yq -o=json . FILE``; provide that in tests."""
    shim = directory / "yq"
    shim.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys, yaml\n"
        "with open(sys.argv[-1], encoding='utf-8') as stream:\n"
        "    print(json.dumps(yaml.safe_load(stream)))\n",
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)


def run_generator(tmp_path: Path, variant: str = "all", flavor: str = "all",
                  **env_overrides: str):
    install_yq_shim(tmp_path)
    output = tmp_path / "github-output"
    summary = tmp_path / "summary"
    proc = subprocess.run(
        ["bash", "-c", generator_script()],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=dict(
            os.environ,
            PATH=f"{tmp_path}:{os.environ['PATH']}",
            FILTER_VARIANT=variant,
            FILTER_FLAVOR=flavor,
            TPM_DISPATCH="false",
            TPM_SCHEDULE="false",
            VISUAL_JOURNEY="false",
            ALLOW_BTRFS="false",
            VIRGL="false",
            VISUAL_INDEX_DIGEST="",
            VISUAL_PLATFORM_DIGEST="",
            GITHUB_OUTPUT=str(output),
            GITHUB_STEP_SUMMARY=str(summary),
        ) | env_overrides,
    )
    return proc, output


def matrix_from(output: Path) -> list[dict[str, str]]:
    line = next(
        line for line in output.read_text(encoding="utf-8").splitlines()
        if line.startswith("matrix=")
    )
    return json.loads(line.removeprefix("matrix="))["include"]


def output_values(output: Path) -> dict[str, str]:
    return {
        line.split("=", 1)[0]: line.split("=", 1)[1]
        for line in output.read_text(encoding="utf-8").splitlines()
        if "=" in line
    }


def test_allow_btrfs_input_reaches_just_through_sudo_rs():
    """#4906: the opt-in must be declared on both triggers and survive sudo.

    luks-e2e.yml is callable, so a chained caller must be able to set the
    input too. The build step uses sudo-rs on ubuntu-latest, which keeps only
    the names in --preserve-env=LIST; an unnamed variable is dropped without
    an error and the LUKS cell installs the old filesystem.
    """
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = doc.get("on", doc.get(True))
    for trigger in ("workflow_dispatch", "workflow_call"):
        spec = triggers[trigger]["inputs"]["allow_btrfs"]
        assert spec["type"] == "boolean", spec
        assert spec["default"] is False, spec
    step = next(s for job in doc["jobs"].values() for s in job.get("steps", [])
                if s.get("name") == "Build dev ISO")
    assert step["env"]["TUNAOS_INSTALLER_ALLOW_BTRFS"] == (
        "${{ inputs.allow_btrfs && '1' || '' }}"), step["env"]
    assert "--preserve-env=" in step["run"], step["run"]
    assert "TUNAOS_INSTALLER_ALLOW_BTRFS" in step["run"], step["run"]


def test_default_matrix_never_schedules_headless_base_derivatives(tmp_path):
    """base-hwe/base-nvidia cannot satisfy this workflow's login gate.

    Run 33506738063 spent two jobs on each applicable variant even though those
    images deliberately have no graphical login target. They are base kernel
    and driver overlays, not desktop cells.
    """
    proc, output = run_generator(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cells = matrix_from(output)
    flavors = {cell["flavor"] for cell in cells}

    headless = {
        flavor for flavor in flavors
        if flavor == "base" or flavor.startswith("base-")
    }
    assert not headless
    # Control: graphical derivatives remain covered; this is not an accidental
    # return to the five unqualified desktop names only.
    assert "gnome-hwe" in flavors
    assert "gnome-nvidia" in flavors


def test_headless_base_dispatch_fails_before_runner_fanout(tmp_path):
    proc, output = run_generator(tmp_path, variant="yellowfin", flavor="base-hwe")
    assert proc.returncode != 0
    assert not output.exists() or "matrix" not in output_values(output)


def test_timelapse_outputs_cover_plain_desktops_only(tmp_path):
    proc, output = run_generator(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    values = output_values(output)
    desktops = set(json.loads(values["base_desktops"]))
    assert {"gnome", "kde", "cosmic", "niri", "xfce", "pantheon"} <= desktops
    metadata = json.loads(
        (ROOT / "docs" / "iso-builder.flavors.json").read_text(encoding="utf-8")
    )["flavors"]
    plain = {entry["id"] for entry in metadata if entry["id"] == entry["desktop"]}
    assert desktops <= plain
    assert not desktops & {"gnome-hwe", "gnome-nvidia", "gnome-x13s", "gnome-t2", "base"}

    cells = json.loads(values["base_cells"])
    assert cells
    layered = {entry["id"] for entry in metadata} - plain
    assert not any(cell.endswith(f"-{flavor}") for flavor in layered for cell in cells)


def test_timelapse_publication_is_only_enabled_for_the_full_matrix(tmp_path):
    proc, output = run_generator(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert output_values(output)["publish_latest"] == "true"

    filtered = tmp_path / "filtered"
    filtered.mkdir()
    proc, output = run_generator(filtered, variant="yellowfin")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert output_values(output)["publish_latest"] == "false"

    # A btrfs opt-in sweep (#4906) is not the shipped filesystem.
    opted_in = tmp_path / "opted-in"
    opted_in.mkdir()
    proc, output = run_generator(opted_in, ALLOW_BTRFS="true")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert output_values(output)["publish_latest"] == "false"


def test_tuna_image_admission_does_not_expand_luks_matrix(tmp_path, monkeypatch):
    # Run the actual generator with Tuna Desktop (formerly Roost) enabled,
    # not the currently held row.
    config = yaml.safe_load((ROOT / ".github/build-config.yml").read_text())
    marlin = next(v for v in config["variants"] if v["id"] == "marlin")
    tuna = next(f for f in marlin["flavors"] if f["id"] == "tuna")
    tuna["build_image"] = True
    fixture = tmp_path / "fixture.yml"
    fixture.write_text(yaml.safe_dump(config))
    original = generator_script()
    monkeypatch.setattr(__import__(__name__, fromlist=["generator_script"]),
                        "generator_script", lambda: original.replace(".github/build-config.yml", str(fixture)))
    proc, output = run_generator(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cells = matrix_from(output)
    assert {"variant": "marlin", "flavor": "gnome"} in cells
    assert {"variant": "marlin", "flavor": "tuna"} not in cells
    assert "tuna" not in json.loads(output_values(output)["base_desktops"])


@pytest.mark.parametrize("tpm_source", ["TPM_DISPATCH", "TPM_SCHEDULE"])
def test_visual_journey_rejects_extra_tpm_boot_before_runner_fanout(tmp_path, tpm_source):
    proc, output = run_generator(
        tmp_path, variant="yellowfin", flavor="gnome",
        VISUAL_JOURNEY="true",
        VISUAL_INDEX_DIGEST="sha256:" + "a" * 64,
        VISUAL_PLATFORM_DIGEST="sha256:" + "b" * 64,
        **{tpm_source: "true"},
    )
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert not output.exists(), "a refused visual journey must not publish a matrix"


def test_the_dev_iso_run_declares_its_evidence_a_modified_canary() -> None:
    """The workflow builds a dev ISO, so its checkpoint summary must say so
    (#3475), and the declaration must survive sudo."""
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    (step,) = [
        step for job in workflow["jobs"].values() for step in job.get("steps", [])
        if "./scripts/iso-e2e.sh" in step.get("run", "") and "--luks" in step["run"]
    ]
    assert step["env"]["TUNAOS_EVIDENCE_CLASS"] == "modified-canary"
    assert 'TUNAOS_EVIDENCE_CLASS="$TUNAOS_EVIDENCE_CLASS"' in step["run"]
