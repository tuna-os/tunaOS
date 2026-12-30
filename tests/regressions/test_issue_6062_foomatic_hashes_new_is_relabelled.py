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


def _run_checks(
    tmp_path: Path, restorecon_body: str | None, create: bool, rpm_body: str | None = None
):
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
    if rpm_body is not None:
        rpm = bindir / "rpm"
        rpm.write_text(f"#!/bin/bash\n{rpm_body}\n")
        rpm.chmod(0o755)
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


# A stand-in rpm that behaves like the real one: a glob is expanded only with
# -a, and without it rpm prints "package <glob> is not installed" on stdout.
RPM_STUB = r"""
case "$*" in
  "-qf "*) echo "cups-filters-1.0-1.fc43.x86_64"; exit 0 ;;
  "-qa --scripts *foomatic*")
    echo "postinstall scriptlet (using /bin/sh):"
    echo "/usr/bin/foomatic-hash-update /etc/foomatic/hashes.d/hashes.new"
    echo "unrelated line"
    exit 0 ;;
  "-q --scripts "*) echo "package $3 is not installed"; exit 1 ;;
esac
exit 2
"""


def test_scriptlets_are_collected_from_installed_foomatic_packages(tmp_path):
    lines = _run_checks(tmp_path, "exit 0", create=True, rpm_body=RPM_STUB)
    scriptlets = [ln for ln in lines if ln.startswith("#   scriptlet: ")]
    assert any("foomatic-hash-update" in ln for ln in scriptlets)
    assert not any("is not installed" in ln for ln in scriptlets)
    assert not any("unrelated" in ln for ln in scriptlets)


DROPIN = (
    ROOT
    / "system_files/usr/lib/systemd/system/foomaticrip-upgrade.service.d/10-tunaos-relabel.conf"
)


def test_the_unit_that_writes_hashes_new_relabels_it_after_writing():
    """Measured in run 52016986216 (albacore:gnome): `foomaticrip-upgrade.service`
    (cups-filters-2.0.0-11.el10) started at 14.246 s, after the first
    systemd-tmpfiles pass, and left hashes.new as etc_runtime_t although the
    tmpfiles `z` line was in the image. The relabel has to run in the unit,
    after ExecStart, and must not fail the unit."""
    import configparser

    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read_string(DROPIN.read_text())
    post = cp["Service"]["ExecStartPost"]
    assert post.startswith("-"), "a relabel failure must not fail the unit"
    assert post[1:].split() == [
        "/usr/bin/systemd-tmpfiles",
        "--create",
        "/usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf",
    ]
    assert (ROOT / "system_files/usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf").is_file()
