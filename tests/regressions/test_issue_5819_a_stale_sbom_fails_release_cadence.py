"""tunaOS#5819

The yellowfin:niri build failed from 2026-12-11. Generate Release went on
releasing from the 2026-12-10 SBOM with a green run, then dropped niri from
12-17 to 12-21 when that SBOM left the seven-day window. The cadence gate now
fails while the stream still releases.

Falsification: behavioural — the gate's own shell runs with a six-day-old SBOM.
Remove the SBOM age check and it exits 0.
"""

import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/generate-changelog-release.yml").read_text())


def _run_gate(tmp_path, age_days, **env):
    steps = WORKFLOW["jobs"]["generate-release"]["steps"]
    gate = next(s for s in steps if s.get("name") == "Release cadence health gate")["run"]
    created = datetime.now(timezone.utc) - timedelta(days=age_days, hours=1)
    return subprocess.run(
        ["bash", "-c", gate],
        env={
            "PATH": os.environ["PATH"],
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "SBOM_STALE_DAYS": WORKFLOW["env"]["SBOM_STALE_DAYS"],
            "SBOM_LOOKBACK_DAYS": WORKFLOW["env"]["SBOM_LOOKBACK_DAYS"],
            "SBOM_CREATED": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "SBOM_PACKAGES": "2000",
            "SBOM_RUN_URL": "https://example.org/run",
            "REASON": "ok",
            "RELEASE_OUTCOME": "success",
            "EXISTS": "false",
            "DRY_RUN": "",
            "TAG": "niri-20261216",
            "VARIANT": "yellowfin",
            "STREAM": "niri",
            "CANDIDATES": "9",
            "ARTIFACT": "sbom-yellowfin-niri-linux-amd64",
            **env,
        },
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("age,code", [(0, 0), (2, 0), (3, 1), (6, 1)])
def test_an_old_sbom_fails_the_gate(tmp_path, age, code):
    result = _run_gate(tmp_path, age)
    assert result.returncode == code, result.stdout + result.stderr


def test_a_dry_run_is_not_judged(tmp_path):
    assert _run_gate(tmp_path, 6, DRY_RUN="true").returncode == 0


def test_the_locate_step_reports_the_age_it_judges():
    steps = WORKFLOW["jobs"]["generate-release"]["steps"]
    locate = next(s for s in steps if s.get("id") == "sbom")["run"]
    assert 'echo "created=${CREATED_AT}"' in locate
