"""Pass/fail logic of the real-image removal build check (#6677). No image is built."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "removal_build_check", ROOT / "scripts/removal-build-check.py"
)
CHECK = importlib.util.module_from_spec(spec)
sys.modules["removal_build_check"] = CHECK
spec.loader.exec_module(CHECK)


def test_protected_refusal_passes():
    log = "step\n::error::protected: requested identity is protected: bootc (update-tool)\n"
    assert CHECK.judge_protected(1, log) is None


def test_other_code_fails_protected_case():
    log = (
        "::error::contract-unowned: contract item update-tool /usr/bin/bootc has no native owner\n"
    )
    reason = CHECK.judge_protected(1, log)
    assert reason and "contract-unowned" in reason


def test_mixed_codes_fail_protected_case():
    log = "::error::protected: bootc\n::error::contract-unowned: /usr/bin/bootc\n"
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
    assert set(yaml.safe_load(on["workflow_dispatch"]["inputs"]["variants"]["default"])) == set(
        CHECK.CELLS
    )
    assert "secrets." not in (ROOT / ".github/workflows/removal-build-check.yml").read_text()


def test_apt_derived_build_recreates_the_state_mount_system_wiped():
    # mount-system.sh runs `rm -rf /var`; pkg_refresh does not recreate apt's directories.
    apt = CHECK.containerfile("localhost/grouper:stock-base", "apt")
    assert apt.index("mkdir -p") < apt.index("30-image-packages.sh")
    for path in ("/var/lib/apt/lists/partial", "/var/cache/apt/archives/partial", "/var/log/apt"):
        assert path in apt
    assert "mkdir" not in CHECK.containerfile("localhost/yellowfin:stock-base", "dnf")


def test_derived_build_does_not_mount_over_opt():
    # el10 makes /opt a symlink to /var/opt; 30-image-packages.sh does not use /opt.
    for manager in ("apt", "dnf"):
        assert "dst=/opt" not in CHECK.containerfile("localhost/x:stock-base", manager)


def test_workflow_actions_are_locked_and_local_action_uses_the_workflow_commit():
    text = (ROOT / ".github/workflows/removal-build-check.yml").read_text()
    lock = (ROOT / ".github/workflows/actions.lock").read_text()
    assert "    '.github/workflows/removal-build-check.yml':\n" in lock
    assert "uses: $/.github/actions/setup-yq" in text
    assert "uses: ./" not in text


def test_derived_build_never_reuses_a_cached_layer(monkeypatch, tmp_path):
    # build_scripts is bind-mounted, so the safe layer would otherwise satisfy the protected build.
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return CHECK.subprocess.CompletedProcess(cmd, 0, stdout="")

    monkeypatch.setattr(CHECK.subprocess, "run", fake_run)
    CHECK.build(tmp_path, "localhost/x:t", "localhost/base", "dnf", tmp_path / "log")
    assert "--no-cache" in calls[0]
