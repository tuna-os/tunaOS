"""tunaOS#5686: cap image-build matrix fan-out and serialize overlapping scheduled workflows.

Org-wide hosted Linux runner capacity is capped at 60 concurrent jobs across
tuna-os; unbounded stage matrices in build-variant.yml / build-flavor.yml and
scheduled workflows without concurrency groups allowed overlapping image builds
and sweeps to saturate the pool.

Falsification: structural — reverting strategy.max-parallel from any stage or
artifact job in build-variant.yml or from build-flavor.yml, or removing the
top-level concurrency block from any scheduled workflow (e.g. luks-e2e.yml or
catalog-facts.yml), fails these assertions immediately.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

VARIANT_STAGE_JOBS = (
    "build_base",
    "build_stage2",
    "build_stage3",
    "build_stage4",
    "build_artifacts_s2",
    "build_artifacts_s3",
    "build_artifacts_s4",
)


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _scheduled_workflows() -> list[Path]:
    out = []
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        doc = _load(path)
        on_block = doc.get("on", doc.get(True))
        if isinstance(on_block, dict) and "schedule" in on_block:
            out.append(path)
    return out


def test_build_variant_caps_every_stage_and_artifact_matrix():
    doc = _load(WORKFLOWS / "build-variant.yml")
    jobs = doc["jobs"]
    for job_id in VARIANT_STAGE_JOBS:
        strategy = jobs[job_id]["strategy"]
        cap = strategy.get("max-parallel")
        assert isinstance(cap, int) and 1 <= cap <= 20, (
            f"build-variant.yml job {job_id} must set 1 <= strategy.max-parallel <= 20, got {cap!r}"
        )


def test_build_flavor_caps_cross_variant_fanout():
    doc = _load(WORKFLOWS / "build-flavor.yml")
    strategy = doc["jobs"]["build"]["strategy"]
    variants = strategy["matrix"]["variant"]
    cap = strategy.get("max-parallel")
    assert isinstance(cap, int) and 1 <= cap < len(variants), (
        f"build-flavor.yml must cap max-parallel below its {len(variants)}-variant matrix, "
        f"got {cap!r}"
    )


def test_scheduled_workflows_declare_concurrency_groups():
    scheduled = _scheduled_workflows()
    assert scheduled, "expected scheduled workflows under .github/workflows/"
    missing = []
    for path in scheduled:
        conc = _load(path).get("concurrency")
        if not isinstance(conc, dict) or not str(conc.get("group", "")).strip():
            missing.append(path.name)
    assert not missing, f"scheduled workflows missing top-level concurrency.group: {missing}"


def test_luks_e2e_concurrency_isolates_workflow_call_and_serializes_crons():
    doc = _load(WORKFLOWS / "luks-e2e.yml")
    conc = doc["concurrency"]
    assert conc["cancel-in-progress"] is False
    assert "workflow_call" in conc["group"] and "github.run_id" in conc["group"]
    assert "github.workflow" not in conc["group"]


@pytest.mark.parametrize(
    "path",
    sorted(WORKFLOWS.glob("build-*.yml")),
    ids=lambda p: p.name,
)
def test_per_variant_build_workflows_keep_cancel_in_progress(path: Path):
    if path.name in {
        "build-archlinuxarm-base.yml",
        "build-flavor.yml",
        "build-icefish.yml",
        "build-snapper.yml",
        "build-toolchain.yml",
        "build-variant.yml",
    }:
        return
    conc = _load(path)["concurrency"]
    assert conc["cancel-in-progress"] is True
    assert "workflow_dispatch" in conc["group"]
