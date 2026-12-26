"""tunaOS#6062: /etc/foomatic/hashes.d/hashes.new must carry the policy label.

A clean boot of albacore:gnome had the file labelled etc_runtime_t while the
image's policy says etc_t, so `restorecon -nv` reported it. A tmpfiles.d `z`
line relabels it from the policy on every boot, and does nothing when the
file is absent.

Falsification: delete the file or change the type letter and the test fails.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONF = ROOT / "system_files/usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf"


def test_hashes_new_is_relabelled_from_the_policy():
    lines = [ln.split() for ln in CONF.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines == [["z", "/etc/foomatic/hashes.d/hashes.new", "-", "-", "-", "-", "-"]]


SCRIPT = ROOT / "build_scripts/checks/e2e-runtime-checks.sh"


def _run_checks(tmp_path: Path, restorecon_body: str | None, create: bool):
    import re
    import subprocess

    text = SCRIPT.read_text()
    funcs = "".join(
        re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M).group(0)
        for name in ("check", "foomatic_hashes_new_checks")
    )
    target = tmp_path / "hashes.new"
    if create:
        target.write_text("x")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    if restorecon_body is not None:
        rc = bindir / "restorecon"
        rc.write_text(f"#!/bin/bash\n{restorecon_body}\n")
        rc.chmod(0o755)
    prog = (
        "PASS=0; FAIL=0\nemit() { echo \"$1\"; }\n" + funcs
        + f'foomatic_hashes_new_checks "{target}"\necho "fail=$FAIL"\n'
    )
    out = subprocess.run(
        ["bash", "-c", prog], capture_output=True, text=True, check=True,
        env={"PATH": f"{bindir}:/usr/bin:/bin"},
    )
    return out.stdout.splitlines()


def test_absent_hashes_new_passes(tmp_path):
    lines = _run_checks(tmp_path, "echo should-not-run; exit 1", create=False)
    assert "# foomatic hashes.new: absent" in lines
    assert lines[-1] == "fail=0"


def test_clean_restorecon_passes(tmp_path):
    lines = _run_checks(tmp_path, "exit 0", create=True)
    assert any(ln.startswith("ok - ") and "matches SELinux policy" in ln for ln in lines)
    assert lines[-1] == "fail=0"


def test_restorecon_diff_fails_and_is_printed(tmp_path):
    diff = "Would relabel X from system_u:object_r:etc_runtime_t:s0 to system_u:object_r:etc_t:s0"
    lines = _run_checks(tmp_path, f"echo '{diff}'", create=True)
    assert any(ln.startswith("not ok - ") and "matches SELinux policy" in ln for ln in lines)
    assert any("etc_runtime_t" in ln and ln.startswith("#") for ln in lines)
    assert lines[-1] == "fail=1"
