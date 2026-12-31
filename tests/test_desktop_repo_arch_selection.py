"""A plain repo with `arch` is written only on that machine (tunaOS#5973).

EL10 COSMIC, XFCE and Tuna read different package prefixes on x86_64 and
aarch64, and the repo writer sets skip_if_unavailable=False, so a wrong prefix
fails the build. These run the shipped loop from install-desktop.sh over the
generated manifests, with `uname -m` stubbed.
"""

from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_a_build_only_repo_does_not_ship import FAKE_YQ, ROOT, _block

yaml = pytest.importorskip("yaml")

BASE = "https://repo.tunaos.org/"
EXPECTED = {
    "cosmic": {
        "x86_64": {"repo/10-stream-x86_64/"},
        "aarch64": {"rpm/el10/aarch64/"},
    },
    "xfce": {
        "x86_64": {"xfce/10-stream-x86_64/"},
        "aarch64": {"xfce/10-stream-aarch64/", "rpm/el10/aarch64/"},
    },
    "tuna": {
        "x86_64": {"repo/10/x86_64/", "xfce/10-stream-x86_64/"},
        "aarch64": {"rpm/el10/aarch64/", "xfce/10-stream-aarch64/"},
    },
}


@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
@pytest.mark.parametrize("desktop", sorted(EXPECTED))
def test_el10_writes_the_repositories_of_this_machine(tmp_path, desktop, arch):
    for name, text in {"yq": FAKE_YQ, "uname": f"#!/bin/sh\necho {arch}\n"}.items():
        stub = tmp_path / name
        stub.write_text(text)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    reposd = tmp_path / "yum.repos.d"
    reposd.mkdir()
    manifest = ROOT / "manifests" / "desktops" / f"{desktop}.yaml"
    body = _block("\t_TD_REPO_COUNT=0\n") + "\n" + _block("\t# ── Retire the build-only repos")
    harness = tmp_path / "harness.sh"
    harness.write_text(
        "set -euo pipefail\n"
        f'PATH="{tmp_path}:$PATH"\n'
        f'TUNAOS_REPO_SHIM_PRESENT=0\nsource "{ROOT}/build_scripts/lib/tunaos-repo.sh"\n'
        f'YQ="{tmp_path}/yq"\n_TD_OS=el10\n_TD_MANIFEST="{manifest}"\n'
        + body.replace("/etc/yum.repos.d", str(reposd))
    )
    proc = subprocess.run(["bash", str(harness)], check=False, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr

    written = {}
    for repo in reposd.glob("*.repo"):
        lines = dict(line.split("=", 1) for line in repo.read_text().splitlines()[1:])
        written[lines["baseurl"].removeprefix(BASE)] = lines["gpgcheck"]
    assert set(written) == EXPECTED[desktop][arch]
    assert set(written.values()) == {"1"}
