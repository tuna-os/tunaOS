"""tunaOS#6044: PipeWire failed on some Snapper session starts (Permission denied).

AppArmor denied /run/user/<uid>/pipewire-0.lock: snapd's pipewire interface
allows the socket pipewire-0 and not the lock file next to it. The boot gate
only warned when PipeWire was down, so no gate failed on it.

Falsification: delete snapper/snapd/0009-pipewire-lock-file.patch, or turn the
::error:: branches of pipewire_gate back into ::warning::; each fails a test here.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / "snapper/ci.sh"
PATCHES = sorted((ROOT / "snapper/snapd").glob("*.patch"))

LOCK_RULE = "owner /run/user/[0-9]*/pipewire-[0-9]*.lock rwk,"


def added_lines(patch: Path) -> list[str]:
    return [
        line[1:]
        for line in patch.read_text(encoding="utf-8").splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]


def test_a_snapd_patch_adds_the_pipewire_lock_file_rule():
    adding = [p for p in PATCHES if LOCK_RULE in added_lines(p)]
    assert adding, f"no snapper/snapd patch adds {LOCK_RULE!r}"
    text = adding[0].read_text(encoding="utf-8")
    assert "a/interfaces/builtin/pipewire.go" in text


def test_the_lock_file_rule_is_in_the_slot_snippet_only():
    # The pipewire snap runs the server and creates the lock file; client
    # plugs only get rw on the socket and must not lock the server's file.
    patch = next(p for p in PATCHES if LOCK_RULE in added_lines(p))
    assert added_lines(patch).count(LOCK_RULE) == 1
    assert " owner /run/user/[0-9]*/pipewire-[0-9]-manager rwk," in patch.read_text(
        encoding="utf-8"
    )


def test_the_pipewire_patch_applies_after_the_others_in_order():
    names = [p.name for p in PATCHES]
    assert names == sorted(names)
    assert names.index("0009-pipewire-lock-file.patch") > names.index(
        "0008-session-snap-dbus-label.patch"
    )


def run_gate(tmp_path: Path, report: str | None):
    if report is not None:
        (tmp_path / "last-report.txt").write_text(report, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_SNAPS"}
    env.update(DESKTOP="gnome", EVIDENCE=str(tmp_path), WORK=str(tmp_path / "work"))
    return subprocess.run(
        ["bash", str(CI), "pipewire_gate"], env=env, capture_output=True, text=True
    )


ACTIVE = "SNAPPER-PIPEWIRE gate pipewire=active wireplumber=active\n"


def test_an_active_pipewire_passes(tmp_path):
    out = run_gate(tmp_path, "--- x\n" + ACTIVE)
    assert out.returncode == 0, out.stderr
    assert "::error::" not in out.stderr
    assert "pipewire: active" in (tmp_path / "facts.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "line",
    [
        "SNAPPER-PIPEWIRE gate pipewire=failed wireplumber=active\n",
        "SNAPPER-PIPEWIRE gate pipewire=active wireplumber=inactive\n",
        "SNAPPER-PIPEWIRE gate pipewire=unknown wireplumber=unknown\n",
    ],
    ids=["pipewire-failed", "wireplumber-inactive", "unknown"],
)
def test_a_pipewire_that_is_not_active_fails_the_gate(tmp_path, line):
    out = run_gate(tmp_path, "--- x\n" + line)
    assert out.returncode == 1, out.stderr
    assert "::error::" in out.stderr
    assert "#6044" in out.stderr


def test_the_last_line_of_the_report_decides(tmp_path):
    bad = "SNAPPER-PIPEWIRE gate pipewire=failed wireplumber=active\n"
    assert run_gate(tmp_path, bad + ACTIVE).returncode == 0
    assert run_gate(tmp_path, ACTIVE + bad).returncode == 1


def test_a_report_without_the_line_fails_the_gate(tmp_path):
    out = run_gate(tmp_path, "--- apparmor session denials\nnone\n")
    assert out.returncode == 1, out.stderr
    assert "::error::" in out.stderr


def test_a_desktop_without_the_pipewire_snap_is_not_checked(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_SNAPS"}
    env.update(DESKTOP="kde", EVIDENCE=str(tmp_path), WORK=str(tmp_path / "work"))
    out = subprocess.run(
        ["bash", str(CI), "pipewire_gate"], env=env, capture_output=True, text=True
    )
    assert out.returncode == 0, out.stderr


def test_a_missing_report_fails_the_gate(tmp_path):
    out = run_gate(tmp_path, None)
    assert out.returncode == 1, out.stderr
    assert "::error::" in out.stderr


def test_the_gate_comment_says_it_fails():
    text = CI.read_text(encoding="utf-8")
    comment = re.search(r"((?:^#.*\n)+)pipewire_gate\(\)", text, re.M)
    assert comment, "pipewire_gate has no comment"
    assert "warning" not in comment.group(1).lower()
