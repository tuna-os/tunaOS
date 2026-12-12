"""The infra re-run classifier must watch every variant nightly by its real name.

`workflow_run` matches a workflow's `name:` exactly and stays silent on a name
that matches nothing. "Build Bonito Rawhide" and "Build Flounder Sid" sat in the
list from 2026-09-02 while the workflows were named "Build Bonito-rawhide" and
"Build Flounder-sid", so neither variant's infra failures were ever re-run.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
RERUN = WORKFLOWS / "rerun-infra-failures.yml"
# Same scope as tests/test_rerun_startup_failures.py::test_every_variant_nightly_is_swept.
NOT_A_VARIANT = {"variant", "flavor", "toolchain", "archlinuxarm-base"}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _triggers(doc: dict) -> dict:
    on = doc.get("on", doc.get(True, {}))
    return on if isinstance(on, dict) else {}


def _watched() -> set[str]:
    return set(_triggers(_load(RERUN))["workflow_run"]["workflows"])


def test_every_watched_name_is_a_real_workflow():
    names = {_load(p).get("name") for p in WORKFLOWS.glob("*.y*ml")}
    unknown = sorted(_watched() - names)
    assert not unknown, f"no workflow is named {unknown}; workflow_run never fires for them"


def test_every_scheduled_variant_nightly_is_watched():
    nightlies = set()
    for path in WORKFLOWS.glob("build-*.yml"):
        if path.stem[len("build-"):] in NOT_A_VARIANT:
            continue
        doc = _load(path)
        if _triggers(doc).get("schedule"):
            nightlies.add(doc["name"])
    missing = sorted(nightlies - _watched())
    assert not missing, f"rerun-infra-failures.yml does not watch {missing}"
