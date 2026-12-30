"""tunaOS#6079: EL10 GNOME images reported selinux-policy-targeted 43.1 but compiled the old modules.

Measured on the published yellowfin:gnome and albacore:gnome images of
2026-12-19 (x86_64): the base images set `store-root=/etc/selinux` in
semanage.conf, the 43.1 package writes its modules to /var/lib/selinux, and
`semodule -B` compiled the old modules in /etc/selinux. Of 851 module files,
217-218 matched the package, 507-508 differed and 126 (63 modules, e.g.
systemd-homed, powerprofiles, kmscon) were missing; `mysql` was in use but not
in the package. No build step reported it.

What this holds: the real scripts (build_scripts/selinux-policy-store.sh fix,
build_scripts/checks/verify-selinux-policy-store.sh gate) run against fixture
trees with a stale, a missing and a surplus module. The gate rejects that tree,
the fix makes it pass the gate and runs `semodule -n -B`, and neither touches
an image whose store-root is /var/lib/selinux or that has no SELinux policy.
A fake `rpm` reads a dump the fixture computes from the package files; a fake
`semodule` records its arguments.

Falsification: behavioural -- the stale fixture is the tree that shipped the
incident; `test_gate_rejects_stale_missing_and_surplus_modules` fails if the
gate stops detecting it and `test_fix_makes_the_stale_tree_pass_the_gate` fails
if the fix stops repairing it. The wiring tests are structural: they fail when
install-desktop.sh or the overlay build step stops running the fix and the gate
before the home-label fix, or runs them after an early `exit` (remove the
install-desktop.sh hunk or the Containerfile.overlay lines).
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "build_scripts" / "selinux-policy-store.sh"
GATE = ROOT / "build_scripts" / "checks" / "verify-selinux-policy-store.sh"

PKG_MODULES = {
    "base/cil": b"(type base_t)\n",
    "systemd-homed/cil": b"(type systemd_homed_t)\n",
    "kmscon/cil": b"(type kmscon_t)\n",
    "sshd/cil": b"(type sshd_t)\n(allow sshd_t self (process (fork)))\n",
}
# What the base image composed: sshd differs, two modules are absent, mysql is
# not in the package.
STALE_MODULES = {
    "base/cil": PKG_MODULES["base/cil"],
    "sshd/cil": b"(type sshd_t)\n",
    "mysql/cil": b"(type mysqld_t)\n",
}

_FAKE_RPM = """\
#!/bin/sh
# Fixture rpm: answers only the two queries the scripts make.
while [ $# -gt 0 ]; do
  case "$1" in
    --root) shift ;;
    --dump) cat "$FAKE_RPM_DUMP"; exit 0 ;;
    -q) ;;
    selinux-policy-targeted) [ -f "$FAKE_RPM_DUMP" ] && exit 0 || exit 1 ;;
  esac
  shift
done
"""

_FAKE_SEMODULE = """\
#!/bin/sh
echo "$*" >> "$FAKE_SEMODULE_LOG"
"""


def _write_modules(base: Path, modules: dict[str, bytes]) -> None:
    for rel, data in modules.items():
        f = base / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)


def _tree(
    tmp_path: Path,
    *,
    store_root: str | None = "/etc/selinux",
    in_use: dict[str, bytes] | None = None,
    package: bool = True,
    package_files: bool = True,
) -> tuple[Path, dict[str, str]]:
    root = tmp_path / "root"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (root / "etc/selinux").mkdir(parents=True)
    (root / "etc/selinux/config").write_text("SELINUX=enforcing\nSELINUXTYPE=targeted\n")
    if store_root is not None:
        (root / "etc/selinux/semanage.conf").write_text(
            f"# comment\nmodule-store = direct\nstore-root={store_root}\n"
        )
    pkg_dir = root / "var/lib/selinux/targeted/active/modules/100"
    pkg_prefix = "/var/lib/selinux/targeted/active/modules/100"
    dump = tmp_path / "dump"
    if package:
        if package_files:
            _write_modules(pkg_dir, PKG_MODULES)
        lines = [f"{pkg_prefix} 4096 1 {'0' * 64} 040755 root root 0 0 0 X"]
        for rel, data in PKG_MODULES.items():
            sha = hashlib.sha256(data).hexdigest()
            lines.append(
                f"{pkg_prefix}/{rel} {len(data)} 1 {sha} 0100644 root root 0 0 0 X"
            )
        dump.write_text("\n".join(lines) + "\n")
    if in_use is not None:
        in_use_dir = (
            root / store_root.lstrip("/") / "targeted/active/modules/100"
            if store_root
            else pkg_dir
        )
        _write_modules(in_use_dir, in_use)
    for name, body in (("rpm", _FAKE_RPM), ("semodule", _FAKE_SEMODULE)):
        p = bindir / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "TUNAOS_SELINUX_ROOT": str(root),
        "FAKE_RPM_DUMP": str(dump),
        "FAKE_SEMODULE_LOG": str(tmp_path / "semodule.log"),
    }
    return root, env


def _run(script: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)


def _semodule_calls(env: dict[str, str]) -> list[str]:
    log = Path(env["FAKE_SEMODULE_LOG"])
    return log.read_text().splitlines() if log.exists() else []


def _in_use(root: Path) -> dict[str, bytes]:
    base = root / "etc/selinux/targeted/active/modules/100"
    return {str(f.relative_to(base)): f.read_bytes() for f in base.rglob("*") if f.is_file()}


def test_gate_rejects_stale_missing_and_surplus_modules(tmp_path: Path) -> None:
    _, env = _tree(tmp_path, in_use=STALE_MODULES)
    r = _run(GATE, env)
    assert r.returncode != 0, r.stdout + r.stderr
    assert "different: sshd/cil" in r.stderr
    assert "missing: systemd-homed/cil" in r.stderr
    assert "missing: kmscon/cil" in r.stderr
    assert "not in the package: mysql/cil" in r.stderr
    assert "FAIL" in r.stderr


def test_fix_makes_the_stale_tree_pass_the_gate(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, in_use=STALE_MODULES)
    fixed = _run(FIX, env)
    assert fixed.returncode == 0, fixed.stderr
    assert _in_use(root) == PKG_MODULES
    # The /var/lib/selinux copy is gone and the policy is compiled once, unloaded.
    assert not (root / "var/lib/selinux/targeted/active/modules/100").exists()
    assert _semodule_calls(env) == ["-n -B"]
    assert not list((root / "etc/selinux/targeted/active/modules").glob("100.new"))
    gate = _run(GATE, env)
    assert gate.returncode == 0, gate.stdout + gate.stderr


def test_fix_is_idempotent(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, in_use=STALE_MODULES)
    assert _run(FIX, env).returncode == 0
    again = _run(FIX, env)
    assert again.returncode == 0, again.stderr
    assert _in_use(root) == PKG_MODULES
    assert _semodule_calls(env) == ["-n -B"]


def test_gate_accepts_matching_modules_and_does_not_edit(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, in_use=PKG_MODULES)
    r = _run(GATE, env)
    assert r.returncode == 0, r.stderr
    assert _in_use(root) == PKG_MODULES
    assert _semodule_calls(env) == []


def test_gate_rejects_a_missing_in_use_store(tmp_path: Path) -> None:
    # store-root=/etc/selinux but nothing was ever copied there.
    _, env = _tree(tmp_path, in_use=None)
    r = _run(GATE, env)
    assert r.returncode != 0
    assert "missing: base/cil" in r.stderr


def test_default_store_root_reads_the_package_files_and_is_left_alone(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, store_root=None, in_use=PKG_MODULES)
    assert _run(FIX, env).returncode == 0
    assert _run(GATE, env).returncode == 0
    pkg = root / "var/lib/selinux/targeted/active/modules/100"
    assert {str(f.relative_to(pkg)): f.read_bytes() for f in pkg.rglob("*") if f.is_file()} == PKG_MODULES
    assert _semodule_calls(env) == []


def test_default_store_root_still_fails_the_gate_on_a_drifted_package_copy(tmp_path: Path) -> None:
    drifted = dict(PKG_MODULES, **{"sshd/cil": b"(type sshd_t)\n"})
    _, env = _tree(tmp_path, store_root=None, in_use=drifted)
    r = _run(GATE, env)
    assert r.returncode != 0
    assert "different: sshd/cil" in r.stderr


def test_fix_does_nothing_without_package_modules(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, in_use=STALE_MODULES, package_files=False)
    r = _run(FIX, env)
    assert r.returncode == 0, r.stderr
    assert _in_use(root) == STALE_MODULES
    assert _semodule_calls(env) == []


def test_a_store_that_matches_passes_without_package_modules(tmp_path: Path) -> None:
    # The policy was not upgraded: nothing is in /var/lib/selinux.
    root, env = _tree(tmp_path, in_use=PKG_MODULES, package_files=False)
    assert _run(FIX, env).returncode == 0
    gate = _run(GATE, env)
    assert gate.returncode == 0, gate.stderr
    assert _in_use(root) == PKG_MODULES
    assert _semodule_calls(env) == []


def test_images_without_selinux_policy_are_skipped(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    rpm = bindir / "rpm"
    rpm.write_text(_FAKE_RPM)
    rpm.chmod(rpm.stat().st_mode | stat.S_IXUSR)
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "TUNAOS_SELINUX_ROOT": str(root),
        "FAKE_RPM_DUMP": str(tmp_path / "no-such-dump"),
        "FAKE_SEMODULE_LOG": str(tmp_path / "semodule.log"),
    }
    for script in (FIX, GATE):
        r = _run(script, env)
        assert r.returncode == 0, r.stderr
        assert "nothing to" in r.stderr
    assert not any(root.iterdir())


def test_gate_skips_an_image_without_the_package(tmp_path: Path) -> None:
    _, env = _tree(tmp_path, in_use=STALE_MODULES, package=False)
    r = _run(GATE, env)
    assert r.returncode == 0, r.stderr
    assert "nothing to check" in r.stderr


def test_a_relative_root_is_refused(tmp_path: Path) -> None:
    _, env = _tree(tmp_path, in_use=STALE_MODULES)
    env["TUNAOS_SELINUX_ROOT"] = "relative/root"
    for script in (FIX, GATE):
        r = _run(script, env)
        assert r.returncode != 0
        assert "must be absolute" in r.stderr


def test_a_var_lib_selinux_symlink_prunes_base_only_modules(tmp_path: Path) -> None:
    # rpm-ostree links /var/lib/selinux to /etc/selinux: the package extracted its
    # modules on top of the base-only ones (mysql), so the fix must prune them,
    # keep the package's modules, and still recompile.
    root, env = _tree(
        tmp_path,
        in_use=dict(PKG_MODULES, **{"mysql/cil": b"(type mysqld_t)\n"}),
        package_files=False,
    )
    base = root / "etc/selinux/targeted/active/modules/100"
    (base / "mysql/extra").mkdir()
    (root / "var/lib").mkdir(parents=True)
    (root / "var/lib/selinux").symlink_to("../../etc/selinux")
    assert _run(GATE, env).returncode != 0
    r = _run(FIX, env)
    assert r.returncode == 0, r.stderr
    assert _in_use(root) == PKG_MODULES
    assert not (base / "mysql").exists()
    assert _semodule_calls(env) == ["-n -B"]
    gate = _run(GATE, env)
    assert gate.returncode == 0, gate.stdout + gate.stderr


def test_the_fix_leaves_a_copied_up_store(tmp_path: Path) -> None:
    root, env = _tree(tmp_path, in_use=STALE_MODULES)
    stale = root / "etc/selinux/targeted/tmp"
    stale.mkdir()
    assert _run(FIX, env).returncode == 0
    assert not stale.exists()
    assert not (root / "etc/selinux/targeted.copyup").exists()
    assert _in_use(root) == PKG_MODULES


# ── Wiring ──────────────────────────────────────────────────────────────────


def test_install_desktop_runs_the_store_pair_before_the_home_labels() -> None:
    src = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    fix = src.index('"${_TD_CTX}/build_scripts/selinux-policy-store.sh"')
    gate = src.index('"${_TD_CTX}/build_scripts/checks/verify-selinux-policy-store.sh"')
    home = src.index('"${_TD_CTX}/build_scripts/selinux-home-labels.sh"')
    assert fix < gate < home
    # Being invoked is not being reached: nothing before the step may end the script.
    code = [ln for ln in src[:fix].splitlines() if not ln.lstrip().startswith("#")]
    assert not [ln for ln in code if re.match(r"^exit\b", ln)], "top-level exit before the store step"


def test_overlay_runs_the_store_pair_in_the_step_before_the_home_labels() -> None:
    src = (ROOT / "Containerfile.overlay").read_text()
    steps = [
        s for s in re.split(r"\n(?=RUN )", src) if "selinux-home-labels.sh" in s and s.startswith("RUN")
    ]
    assert len(steps) == 1
    step = steps[0]
    fix = step.index("/build_scripts/selinux-policy-store.sh")
    gate = step.index("/build_scripts/checks/verify-selinux-policy-store.sh")
    home = step.index("/build_scripts/selinux-home-labels.sh")
    assert fix < gate < home
    # Chained with && so a gate failure fails the build.
    assert "&& \\\n    /run/context/build_scripts/checks/verify-selinux-policy-store.sh" in step
    # After every package transaction of the overlay build.
    last_txn = max(
        m.start() for m in re.finditer(r"build_scripts/overlay/|00-copy-files\.sh", src)
    )
    assert src.index(step) > last_txn
