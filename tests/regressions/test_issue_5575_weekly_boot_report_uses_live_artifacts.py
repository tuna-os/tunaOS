"""tunaOS#5575: the weekly boot report must read the artifacts the pipeline makes.

The 2026-12-08 report had `_not available_` in every ISO cell and `e2e ❓` on
67 of 68 cells. Two stale contracts in scripts/generate-boot-report.py caused
it. The ISO column asked for `<variant>-<flavor>-boot-screenshot`; the artifact
pipeline stopped producing that name in 5339b128a and now uploads
`e2e-<variant>-<flavor>-<safeplatform>` containing `10-ready.png`. The status
column read only the fixed albacore:gnome cell in iso-e2e.yml, while the real
per-cell boot evidence is the `iso:<flavor> (<platform>) / ISO <variant>:<flavor>`
job in each variant's build run, whose jobs list paginates past 100 entries.

Falsification: behavioural. Revert any of the three fixes and this file fails.
Restore the retired `<key>-boot-screenshot` lookup and
`test_iso_screenshot_uses_the_current_e2e_artifact` asserts the new artifact
name and returns None. Remove the per-cell build-job lookup and
`test_e2e_uses_the_build_run_iso_job` returns None. Read only the first jobs
page and `test_jobs_are_paginated` loses the job on page two.
"""

from __future__ import annotations

import importlib.util
import io
import os
import sys
import zipfile
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = ROOT / "scripts" / "generate-boot-report.py"

os.environ["GITHUB_REPOSITORY"] = "tuna-os/tunaos"
os.environ["REPORT_DATE"] = "2026-12-08"
os.environ.pop("PREVIOUS_BRANCH", None)

_spec = importlib.util.spec_from_file_location("generate_boot_report_5575", _SCRIPT)
gbr = importlib.util.module_from_spec(_spec)
sys.modules["generate_boot_report_5575"] = gbr
_spec.loader.exec_module(gbr)


def _completed(stdout="", returncode=0):
    import subprocess
    return subprocess.CompletedProcess(args=["gh"], returncode=returncode, stdout=stdout)


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_iso_screenshot_uses_the_current_e2e_artifact(tmp_path):
    combo = gbr.Combo(
        variant="yellowfin", flavor="gnome", build_iso=True, build_qcow2=True,
        platforms=("linux/amd64",),
    )
    artifact = {"artifacts": [{
        "id": 1234,
        "name": "e2e-yellowfin-gnome-linux-amd64",
        "workflow_run": {"id": 47099057314},
        "created_at": "2026-12-03T23:17:12Z",
    }]}
    responses = [
        _completed(__import__("json").dumps(artifact)),
        _completed(_zip({"10-ready.png": b"ready", "00-boot.png": b"boot"})),
    ]
    with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
        info = gbr.fetch_iso_screenshot(combo, tmp_path)

    assert info is not None
    assert info["run_id"] == 47099057314
    assert info["path"].name == "10-ready.png"
    assert info["path"].read_bytes() == b"ready"
    assert "/artifacts/1234/zip" in run.call_args.args[0][-1]


def test_iso_screenshot_skips_expired_and_tries_the_next_arch(tmp_path):
    combo = gbr.Combo(
        variant="yellowfin", flavor="kde", build_iso=True, build_qcow2=False,
        platforms=("linux/amd64", "linux/arm64"),
    )
    expired = {"artifacts": [{
        "id": 1, "expired": True,
        "name": "e2e-yellowfin-kde-linux-amd64",
        "workflow_run": {"id": 1},
        "created_at": "2026-12-03T23:16:30Z",
    }]}
    arm = {"artifacts": [{
        "id": 2,
        "name": "e2e-yellowfin-kde-linux-arm64",
        "workflow_run": {"id": 2},
        "created_at": "2026-12-03T22:37:38Z",
    }]}
    responses = [
        _completed(__import__("json").dumps(expired)),
        _completed(__import__("json").dumps(arm)),
        _completed(_zip({"10-ready.png": b"arm"})),
    ]
    with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
        info = gbr.fetch_iso_screenshot(combo, tmp_path)

    assert info is not None
    assert info["run_id"] == 2
    assert info["path"].read_bytes() == b"arm"
    assert "/artifacts/2/zip" in run.call_args.args[0][-1]


def test_jobs_are_paginated():
    gbr._E2E_JOBS_CACHE = None
    page1 = {"total_count": 202, "jobs": [
        {"name": f"job-{n}", "conclusion": "success"} for n in range(50)
    ]}
    page2 = {"total_count": 202, "jobs": [
        {"name": f"job-{n}", "conclusion": "success"} for n in range(50, 100)
    ]}
    page3 = {"total_count": 202, "jobs": [
        {"name": f"job-{n}", "conclusion": "success"} for n in range(100, 150)
    ]}
    page4 = {"total_count": 202, "jobs": [
        {"name": f"job-{n}", "conclusion": "success"} for n in range(150, 200)
    ]}
    page5 = {"total_count": 202, "jobs": [
        {"name": "iso:gnome (linux-amd64)", "conclusion": "success"},
        {"name": "iso:kde (linux-amd64)", "conclusion": "failure"},
    ]}
    responses = [_completed(__import__("json").dumps(p)) for p in (page1, page2, page3, page4, page5)]
    with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
        jobs = gbr._run_jobs(47099057314)

    assert len(jobs) == 202
    assert run.call_count == 5
    assert "page=5" in run.call_args.args[0][-1]


def test_e2e_uses_the_build_run_iso_job():
    gbr._E2E_JOBS_CACHE = None
    build_run = {"id": 555, "conclusion": "success", "html_url": "https://run/555"}
    jobs = [{
        "name": "🐠-yellowfin / iso:gnome (linux-amd64) / ISO ${{ inputs.variant }}:${{ inputs.flavor }}",
        "conclusion": "success",
        "html_url": "https://job/gnome",
    }]
    with mock.patch.object(gbr, "_run_jobs", return_value=jobs), \
         mock.patch.object(gbr, "_candidate_build_runs", return_value=[build_run]), \
         mock.patch.object(gbr, "latest_workflow_run", return_value=None):
        out = gbr.e2e_status_for("yellowfin", "gnome", build_run)

    assert out == {"conclusion": "success", "html_url": "https://job/gnome"}


def test_e2e_does_not_borrow_a_sibling_cell():
    gbr._E2E_JOBS_CACHE = None
    build_run = {"id": 555, "conclusion": "success", "html_url": "https://run/555"}
    jobs = [{
        "name": "🐠-yellowfin / iso:gnome-nvidia (linux-amd64) / ISO yellowfin:gnome-nvidia",
        "conclusion": "success",
        "html_url": "https://job/gnome-nvidia",
    }]
    with mock.patch.object(gbr, "_run_jobs", return_value=jobs), \
         mock.patch.object(gbr, "_candidate_build_runs", return_value=[build_run]), \
         mock.patch.object(gbr, "latest_workflow_run", return_value=None):
        assert gbr.e2e_status_for("yellowfin", "gnome", build_run) is None


def test_e2e_ignores_skipped_iso_jobs_and_uses_the_evidence_run():
    gbr._E2E_JOBS_CACHE = None
    jobs = [{
        "name": "🐠-yellowfin / iso:gnome (linux-amd64) / ISO ${{ inputs.variant }}:${{ inputs.flavor }}",
        "conclusion": "skipped",
        "html_url": "https://job/skipped",
    }]
    evidence = [{
        "name": "🐠-yellowfin / iso:gnome (linux-amd64) / ISO yellowfin:gnome",
        "conclusion": "success",
        "html_url": "https://job/evidence",
    }]

    def jobs_for(run_id):
        return jobs if run_id == 1 else evidence

    with mock.patch.object(gbr, "_run_jobs", side_effect=jobs_for), \
         mock.patch.object(gbr, "_candidate_build_runs", return_value=[{"id": 1}]), \
         mock.patch.object(gbr, "latest_workflow_run", return_value=None):
        out = gbr.e2e_status_for("yellowfin", "gnome", {"id": 1}, iso_run_id=2)

    assert out == {"conclusion": "success", "html_url": "https://job/evidence"}


def test_latest_workflow_run_asks_for_completed_runs():
    runs = {"workflow_runs": [{"id": 9, "conclusion": "success"}]}
    with mock.patch.object(gbr.subprocess, "run",
                           return_value=_completed(__import__("json").dumps(runs))) as run:
        assert gbr.latest_workflow_run("build-yellowfin.yml") == {"id": 9, "conclusion": "success"}
    assert "status=completed" in run.call_args.args[0][-1]


@pytest.fixture(autouse=True)
def _reset_caches():
    gbr._E2E_JOBS_CACHE = None
    gbr._BUILD_RUNS_CACHE = {}
    yield
    gbr._E2E_JOBS_CACHE = None
    gbr._BUILD_RUNS_CACHE = {}