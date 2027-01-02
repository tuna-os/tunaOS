"""tunaOS#6584: hummingbird:tuna must install the patched xdg-desktop-portal-gnome.

utah-packages (priority 4) ships 51.0-1.hum1.bfin and outranks tunaos-hummingbird
(priority 5), which publishes 51.0-2.bfin1 with tuna-notification-reply-with-text.patch.
The repository block of install-desktop.sh writes one .repo file per manifest repo;
it must write `excludepkgs` for utah-packages in the Tuna profile only.

Falsification: drop `excludepkgs` from the Tuna utah-packages repo, or make the
installer ignore the key, and the first test fails; add it to gnome or cosmic and
the second fails.
"""
from __future__ import annotations

import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "desktop" / "install-desktop.sh"

FAKE_YQ = """#!/usr/bin/env python3
import re, sys, yaml
expr, path = sys.argv[2], sys.argv[3]
doc = yaml.safe_load(open(path))
m = re.fullmatch(r"\\.packages\\.(\\w+) \\| type", expr)
if m:
    print("!!map" if isinstance(doc["packages"].get(m.group(1)), dict) else "!!null")
    sys.exit(0)
m = re.fullmatch(r"\\.packages\\.(\\w+)\\.repos \\| length // 0", expr)
if m:
    print(len(doc["packages"][m.group(1)].get("repos") or []))
    sys.exit(0)
m = re.fullmatch(r"\\.packages\\.(\\w+)\\.repos\\[(\\d+)\\]\\.(\\w+)(?: // (.*))?", expr)
if m:
    os_, i, field, default = m.groups()
    v = doc["packages"][os_]["repos"][int(i)].get(field)
    if v is None:
        print("" if default == '""' else (default if default is not None else "null"))
    else:
        print(str(v).lower() if isinstance(v, bool) else v)
    sys.exit(0)
sys.exit(1)
"""


@pytest.fixture(scope="module")
def manifests():
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "config.py"), "generate"],
        cwd=ROOT, check=True, capture_output=True,
    )
    return ROOT / "manifests" / "desktops"


def _repo_files(tmp_path, manifest):
    src = SCRIPT.read_text()
    start = src.index("\t_TD_REPO_COUNT=0\n")
    end = src.index("\tdone\n", start) + len("\tdone\n")
    yq = tmp_path / "yq"
    yq.write_text(FAKE_YQ)
    yq.chmod(yq.stat().st_mode | stat.S_IEXEC)
    reposd = tmp_path / "yum.repos.d"
    reposd.mkdir()
    harness = tmp_path / "harness.sh"
    harness.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f'TUNAOS_REPO_SHIM_PRESENT=1\nsource "{ROOT / "build_scripts" / "lib" / "tunaos-repo.sh"}"\n'
        f'YQ="{yq}"\n_TD_OS=hummingbird\n_TD_MANIFEST="{manifest}"\n'
        + textwrap.dedent(src[start:end]).replace("/etc/yum.repos.d", str(reposd))
    )
    proc = subprocess.run(["bash", str(harness)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return {p.stem: p.read_text() for p in reposd.glob("*.repo")}


def test_tuna_takes_only_the_portal_from_tunaos_hummingbird(tmp_path, manifests):
    repos = _repo_files(tmp_path, manifests / "tuna.yaml")
    assert "excludepkgs=xdg-desktop-portal-gnome\n" in repos["utah-packages"]
    assert "priority=4" in repos["utah-packages"]
    assert "excludepkgs" not in repos["tunaos-hummingbird"]


@pytest.mark.parametrize("desktop", ["gnome", "cosmic"])
def test_other_desktops_repository_files_are_unchanged(tmp_path, manifests, desktop):
    repos = _repo_files(tmp_path, manifests / f"{desktop}.yaml")
    assert repos and all("excludepkgs" not in text for text in repos.values())


def test_tuna_requires_the_patched_portal_build(manifests):
    data = yaml.safe_load((manifests / "tuna.yaml").read_text())
    required = data["packages"]["hummingbird"]["packages"]
    assert "xdg-desktop-portal-gnome >= 51.0-2.bfin1" in required
    assert "xdg-desktop-portal-gnome" not in required
