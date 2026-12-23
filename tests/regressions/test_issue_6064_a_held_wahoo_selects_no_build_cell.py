"""tunaOS#6064: a wahoo build cannot pass while ELN lacks its codec packages.

`wahoo:tuna` failed in `10-base-packages.sh` (run 51120540747, job
157917756683) on a pull request that touches no package. The script installs
`libavcodec-free` and `gstreamer1-plugin-libav` strictly. The ELN compose of
2026-12-23 has no `gstreamer1-plugin-libav` on x86_64 or aarch64, so each wahoo
base build fails. Wahoo is held with `build_image = false` in tunaos.toml.

These tests run the real "Generate Matrix" step of build-variant.yml. Build
Wahoo (schedule) and Tuna PR images (pull_request) both call that workflow. The
step must select no wahoo cell, and it must exit 0 with nothing selected.

When the hold ends, delete `test_the_wahoo_hold_selects_no_cell` with it. The
other tests are about any variant whose flavors are all held, and they stay.

Falsification: behavioural. With `build_image = true` on the wahoo flavors, the
step selects five cells for the schedule and one for a pull request.
"""

import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/build-variant.yml").read_text())
CONFIG = yaml.safe_load((ROOT / ".github/build-config.yml").read_text())
MATRICES = ("stage1_matrix", "stage2_matrix", "stage3_matrix", "stage4_matrix",
            "artifact_s2_matrix", "artifact_s3_matrix", "artifact_s4_matrix")
# (event, flavor input) of build-wahoo.yml's cron and of tuna-pr-images.yml.
CALLERS = [("schedule", "all"), ("pull_request", "tuna")]


def generate(tmp_path: Path, config: dict, variant: str, event: str, flavor: str) -> dict:
    """Run the matrix step on `config` and return its outputs."""
    if shutil.which("jq") is None:
        pytest.skip("jq is not installed")
    step = next(s for s in WORKFLOW["jobs"]["generate_matrix"]["steps"]
                if s.get("id") == "set-matrix")
    # yq turns the config into JSON. Other reads ([build.publish]) are unset here.
    (tmp_path / "config.json").write_text(json.dumps(config))
    yq = tmp_path / "bin" / "yq"
    yq.parent.mkdir()
    yq.write_text(f'#!/bin/sh\n[ "$1" = -o=json ] || exit 0\nexec cat "{tmp_path}/config.json"\n')
    yq.chmod(0o755)
    output = tmp_path / "output"
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=ROOT,
        env={"PATH": f"{yq.parent}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path),
             "GITHUB_OUTPUT": str(output), "FILTER_VARIANT": variant, "FILTER_FLAVOR": flavor,
             "EVENT_NAME": event, "TRIGGERING_ACTOR": "", "SCHEDULE_CRON": ""},
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


def cells(outputs: dict) -> list[str]:
    return [row["flavor"] for name in MATRICES for row in json.loads(outputs[name])["include"]]


@pytest.mark.parametrize(("event", "flavor"), CALLERS)
def test_the_wahoo_hold_selects_no_cell(tmp_path, event, flavor):
    assert cells(generate(tmp_path, CONFIG, "wahoo", event, flavor)) == []


@pytest.mark.parametrize(("event", "flavor"), CALLERS)
def test_a_fully_held_variant_gives_empty_matrices_and_exits_zero(tmp_path, event, flavor):
    config = copy.deepcopy(CONFIG)
    held = next(v for v in config["variants"] if v["id"] == "stingray")
    for entry in held["flavors"]:
        entry["build_image"] = False
    outputs = generate(tmp_path, config, "stingray", event, flavor)
    assert cells(outputs) == []
    assert {outputs[f"artifact_s{n}_count"] for n in (2, 3, 4)} == {"0"}


def test_the_step_still_selects_cells_of_a_variant_that_is_not_held(tmp_path):
    """Without this, a harness that always selects nothing would pass."""
    assert "tuna" in cells(generate(tmp_path, CONFIG, "stingray", "pull_request", "tuna"))


def test_each_matrix_job_is_skipped_when_its_matrix_is_empty():
    """GitHub fails a job that expands an empty matrix, so `if` must skip it."""
    seen = 0
    for name, job in WORKFLOW["jobs"].items():
        used = re.search(r"outputs\.(\w+)_matrix", str(job.get("strategy", {}).get("matrix", "")))
        if not used:
            continue
        seen += 1
        guards = (f"outputs.{used[1]}_matrix).include[0]", f"outputs.{used[1]}_count != '0'")
        assert any(guard in job["if"] for guard in guards), name
    assert seen == len(MATRICES)
