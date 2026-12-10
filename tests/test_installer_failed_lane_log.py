"""A failed installer lane shows its verdict and serial console in the job log.

Falsification: drop the step from image-installer.yml, stop printing a
failed stage's error or the serial tail, or print a recovery key, and a
test here fails.
"""
import json
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/installer-e2e/failed_lane_log.py"
KEY = "-".join(["cbdefghi"] * 8)


def test_prints_failed_stage_and_serial_tail_without_keys(tmp_path):
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "usb-stages.json").write_text(json.dumps({
        "boot": "usb", "code": 1,
        "stages": [{"id": "live-boot", "status": "fail", "error": "ssh never answered"}]}))
    (tmp_path / "serial-usb.log").write_text("\n".join(f"line {i}" for i in range(300)) + f"\nkey {KEY}\n")
    out = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path), "20"],
                         capture_output=True, text=True, check=True).stdout
    assert "usb-stages.json: code 1" in out
    assert "live-boot: fail: ssh never answered" in out
    assert "line 299" in out and "line 200" not in out
    assert KEY not in out and "<recovery key>" in out


def test_missing_evidence_is_not_an_error(tmp_path):
    result = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert result.returncode == 0
    assert "no lane verdicts" in result.stdout


def test_workflow_runs_it_on_failure_before_the_upload():
    steps = yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())["jobs"]["e2e"]["steps"]
    names = [s.get("name") for s in steps]
    step = steps[names.index("Show the evidence of a failed lane")]
    assert step["if"] == "failure()"
    assert "failed_lane_log.py" in step["run"]
    assert names.index("Show the evidence of a failed lane") < names.index("Upload evidence")
