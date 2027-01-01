"""Pass/fail logic of the real-image removal build check (#6677). No image is built."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("removal_build_check", ROOT / "scripts/removal-build-check.py")
CHECK = importlib.util.module_from_spec(spec)
sys.modules["removal_build_check"] = CHECK
spec.loader.exec_module(CHECK)


def test_protected_refusal_passes():
    log = "step\n::error::protected: requested identity is protected: bootc (update-tool)\n"
    assert CHECK.judge_protected(1, log) is None


def test_other_code_fails_protected_case():
    log = "::error::contract-unowned: contract item update-tool /usr/bin/bootc has no native owner\n"
    reason = CHECK.judge_protected(1, log)
    assert reason and "contract-unowned" in reason


def test_protected_build_that_succeeds_or_has_no_code_fails():
    assert CHECK.judge_protected(0, "::error::protected: x") is not None
    assert "no ::error:: code" in CHECK.judge_protected(1, "boom")


def test_safe_case_needs_success_and_receipt_naming_the_package():
    receipt = "# header\nmanager\tdnf\nremoved\ttree\n"
    assert CHECK.judge_safe(0, receipt, "tree") is None
    assert CHECK.judge_safe(1, receipt, "tree")
    assert CHECK.judge_safe(0, None, "tree")
    assert CHECK.judge_safe(0, "removed\ttreetop\n", "tree")


def test_rows_are_remove_rows_of_the_variant_manager():
    cell = CHECK.CELLS["grouper"]
    assert CHECK.rows(cell, "grouper", [("remove", "bootc")]) == "grouper\tapt\tremove\tbootc\n"


def test_workflow_is_read_only_manual_and_covers_both_variants():
    document = yaml.safe_load((ROOT / ".github/workflows/removal-build-check.yml").read_text())
    on = document.get("on", document.get(True))
    assert set(on) == {"workflow_dispatch"}
    assert document["permissions"] == {"contents": "read"}
    assert set(CHECK.CELLS) == {"yellowfin", "grouper"}
    assert set(yaml.safe_load(on["workflow_dispatch"]["inputs"]["variants"]["default"])) == set(CHECK.CELLS)
    assert "secrets." not in (ROOT / ".github/workflows/removal-build-check.yml").read_text()
