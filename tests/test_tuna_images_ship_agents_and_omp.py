"""Every Tuna image has the Agents app and omp, the host program it runs.

Agents signs in and chats through the host's `omp`, so either one alone is of
no use (tuna-os/tuna-desktop#3057).
"""

import hashlib
import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "build_scripts/desktop/tuna-omp.sh"


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/lib/{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


CONFIG = module("tunaos_config").load()


def test_omp_and_agents_are_on_the_same_desktops():
    policy = module("flatpak_preinstall")
    with_omp = {name for name, profile in CONFIG["desktops"].items() if "tuna-omp" in profile.get("after_install", [])}
    assert with_omp == {name for name in CONFIG["desktops"] if name == "tuna" or name.startswith("tuna-")}
    with_agents = {
        name for name in CONFIG["desktops"] if "-" not in name
        and "org.tunaos.Agents" in {app["id"] for app in policy.apps(CONFIG, name)}
    }
    assert with_agents == {"tuna"}


def install(tmp_path, *, version=None, corrupt=False, machine="x86_64"):
    """Source the hook as install-desktop.sh does, against a local release."""
    text = HOOK.read_text()
    pinned = re.search(r'_TUNA_OMP_VERSION="v([^"]+)"', text).group(1)
    release, stubs, root = tmp_path / "release", tmp_path / "stubs", tmp_path / "root"
    for directory in (release, stubs, root):
        directory.mkdir()
    (release / "LICENSE").write_text("MIT\n")
    for arch in ("x64", "arm64"):
        payload = release / f"omp-linux-{arch}"
        payload.write_text(f"#!/bin/sh\necho omp/{version or pinned}\n")
        digest = hashlib.sha256(payload.read_bytes()).hexdigest()
        text = re.sub(rf'({arch}\) OMP_SHA256=")[0-9a-f]+', rf"\g<1>{digest}", text)
        if corrupt:
            payload.write_text(payload.read_text() + "# changed\n")
    digest = hashlib.sha256((release / "LICENSE").read_bytes()).hexdigest()
    text = re.sub(r'(OMP_LICENSE_SHA256=")[0-9a-f]+', rf"\g<1>{digest}", text)
    (tmp_path / "hook.sh").write_text(text)
    (stubs / "uname").write_text(f"#!/bin/sh\necho {machine}\n")
    (stubs / "curl").write_text(
        '#!/bin/sh\nwhile [ $# -gt 1 ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
        f'cp "{release}/${{1##*/}}" "$out"\n'
    )
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "TUNAOS_OMP_ROOT": str(root)}
    result = subprocess.run(
        ["bash", "-c", 'set -euo pipefail; source "$1"; echo NEXT-HOOK', "_", str(tmp_path / "hook.sh")],
        env=env, text=True, capture_output=True,
    )
    return result, root


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_the_hook_installs_omp_and_its_license(tmp_path, machine):
    result, root = install(tmp_path, machine=machine)
    assert result.returncode == 0, result.stderr
    assert "NEXT-HOOK" in result.stdout
    assert os.access(root / "usr/bin/omp", os.X_OK)
    assert (root / "usr/share/licenses/omp/LICENSE").is_file()


@pytest.mark.parametrize("fault", [{"corrupt": True}, {"version": "0.0.1"}, {"machine": "riscv64"}])
def test_a_wrong_download_stops_the_build(tmp_path, fault):
    result, _ = install(tmp_path, **fault)
    assert result.returncode != 0
    assert "NEXT-HOOK" not in result.stdout


def test_a_changed_download_is_not_installed(tmp_path):
    _, root = install(tmp_path, corrupt=True)
    assert not (root / "usr/bin/omp").exists()
