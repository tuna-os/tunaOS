"""tunaOS#6068: Skipjack shipped the kernel and boot files of 2026-11-13.

CentOS stopped rebuilding its bootc image and nothing updated the kernel in it.
`dnf upgrade` alone returns 0 with old boot files and can leave a second kernel
directory, so update-kernel-and-boot-files.sh checks both after the upgrade.

Falsification: behavioural. The tests run the script against a temporary image
root with fake `rpm`, `dnf` and `bootupctl` commands. Without the one-kernel
check, the payload refresh, the digest check or the kernel lock, a test fails.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/update-kernel-and-boot-files.sh"
OLD, NEW = "6.12.0-284.el10", "6.12.0-295.el10"

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state = Path(os.environ["STATE"]); s = json.loads(state.read_text())
root = Path(os.environ["TUNAOS_SYSROOT"]); name = Path(sys.argv[0]).name; args = sys.argv[1:]
with open(os.environ["LOG"], "a") as log: print(name, *args, file=log)
OLD, NEW = "%(old)s", "%(new)s"
def digest(package): return __import__("hashlib").sha256((package + s[package]).encode()).hexdigest()
FILES = {"shim-x64": "/boot/efi/EFI/centos/shimx64.efi", "grub2-efi-x64": "/boot/efi/EFI/centos/grubx64.efi"}
def write(package):
    path = root / FILES[package].lstrip("/"); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(package + s[package])
if name == "dnf":
    if "upgrade" in args:
        s["kernel"] = [OLD, NEW] if s.get("two_kernels") else [NEW]
        tree = root / "usr/lib/modules" / (NEW + ".x86_64"); tree.mkdir(parents=True, exist_ok=True)
        for f in ("vmlinuz", "modules.dep"): (tree / f).write_text("new")
        if s["grub2-efi-x64"] != "2.12-61.el10":
            s["grub2-efi-x64"] = "2.12-61.el10"; write("grub2-efi-x64")
    if "reinstall" in args:
        for p in FILES: write(p)
    if args[:2] == ["versionlock", "add"] and not s.get("lock_fails"): s["locks"] = args[2:]
    if args[:2] == ["versionlock", "list"]: print(*s.get("locks", []), sep="\n")
elif name == "bootupctl":
    source = root / "usr/lib/ostree-boot/efi/EFI"; target = root / "usr/lib/bootupd/updates"
    if not s.get("bootupctl_is_broken"):
        target.mkdir(parents=True); source.rename(target / "EFI")
        (target / "EFI.json").write_text(json.dumps({"version": ",".join(
            p + "-" + ("1:" if p.startswith("grub") else "") + s[p] + ".x86_64" for p in ("grub2-efi-x64", "shim-x64"))}))
elif "--dump" in args:
    if s.get("dump_fails"): sys.exit(1)
    for p in FILES:
        if p in args and p != s.get("no_efi_file_of"): print(FILES[p], 1, 1, digest(p), "0100700 root root 0 0 0 X")
elif "-qa" in args:
    if args[-1] == "%%{NAME}\\n": print("bash", *FILES, sep="\n")
    else: print(*("kernel-core.x86_64 " + v for v in s["kernel"]), sep="\n")
else:
    p = args[-1]
    if p in ("kernel", "kernel-core", "kernel-modules"):
        for v in s["kernel"] if p != "kernel-modules" else s.get("modules", s["kernel"]): print(v + ".x86_64")
    elif p in FILES:
        for q in FILES:
            if q in args: print(q + "-" + ("1:" if q.startswith("grub") else "") + s[q])
    else: sys.exit(1)
state.write_text(json.dumps(s))
''' % {"old": OLD, "new": NEW}


def run(tmp_path: Path, **options):
    root = tmp_path / "root"
    payload = root / "usr/lib/bootupd/updates/EFI/centos"
    payload.mkdir(parents=True)
    state = {"kernel": [OLD], "shim-x64": "16.1-1.el10", "grub2-efi-x64": "2.12-58.el10", **options}
    (payload / "shimx64.efi").write_text("shim-x64" + state["shim-x64"])
    (payload / "grubx64.efi").write_text("grub2-efi-x64" + state["grub2-efi-x64"])
    (payload.parents[1] / "EFI.json").write_text(
        f'{{"version":"grub2-efi-x64-1:{state["grub2-efi-x64"]}.x86_64,shim-x64-{state["shim-x64"]}.x86_64"}}')
    old_tree = root / "usr/lib/modules" / f"{OLD}.x86_64"
    old_tree.mkdir(parents=True)
    (old_tree / "initramfs.img").write_text("old")
    (root / "usr/lib/modules/kabi-rhel100").mkdir()
    (tmp_path / "state").write_text(json.dumps(state))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("rpm", "dnf", "bootupctl"):
        (bindir / name).write_text(FAKE)
        (bindir / name).chmod(0o755)
    env = {
        **os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "TUNAOS_SYSROOT": str(root),
        "STATE": str(tmp_path / "state"), "LOG": str(tmp_path / "log"), "DNF_RETRY_ATTEMPTS": "1"}
    # 10-base-packages.sh upgrades the packages before it runs the script.
    subprocess.run([str(bindir / "dnf"), "-y", "upgrade"], check=True, env=env)
    result = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env)
    return result, root, (tmp_path / "log").read_text(), json.loads((tmp_path / "state").read_text())


def test_the_update_leaves_one_locked_kernel(tmp_path):
    result, root, _, state = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert {p.name for p in (root / "usr/lib/modules").iterdir()} == {f"{NEW}.x86_64", "kabi-rhel100"}
    # kernel-devel is not installed; only a full version holds it.
    assert {f"kernel-core-{NEW}", f"kernel-devel-{NEW}"} <= set(state["locks"])


def test_bootc_gets_the_boot_files_of_the_updated_packages(tmp_path):
    result, root, _, _ = run(tmp_path)
    assert result.returncode == 0, result.stderr
    updates = root / "usr/lib/bootupd/updates"
    assert (updates / "EFI/centos/grubx64.efi").read_text() == "grub2-efi-x642.12-61.el10"
    assert (updates / "EFI/centos/shimx64.efi").read_text() == "shim-x6416.1-1.el10"
    assert "1:2.12-61.el10" in (updates / "EFI.json").read_text()


def test_a_current_payload_is_not_rebuilt(tmp_path):
    result, _, log, _ = run(tmp_path, **{"grub2-efi-x64": "2.12-61.el10"})
    assert result.returncode == 0, result.stderr
    assert "bootupctl" not in log


@pytest.mark.parametrize("fault", [
    {"two_kernels": True},
    {"modules": [OLD]},
    {"bootupctl_is_broken": True},
    {"lock_fails": True},
    {"dump_fails": True, "grub2-efi-x64": "2.12-61.el10"},
    {"no_efi_file_of": "grub2-efi-x64", "grub2-efi-x64": "2.12-61.el10"},
], ids=lambda fault: next(iter(fault)))
def test_each_fault_stops_the_build(tmp_path, fault):
    result, _, _, _ = run(tmp_path, **fault)
    assert result.returncode != 0
