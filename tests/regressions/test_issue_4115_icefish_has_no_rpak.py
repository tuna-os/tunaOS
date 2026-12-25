"""tunaOS#4115: the runtime contract must not require rpak on Icefish.

Icefish (NixOS) runs the shared verify-desktop-experience.sh with --runtime but
ships no rpak and no rpak stamp, so requiring both there made every Icefish
desktop print TUNAOS_DESKTOP_CONTRACT_FAIL whatever its real state was.

Falsification: behavioural -- without the NixOS exemption in
check_rpak_runtime, test_icefish_is_not_failed_for_lacking_rpak goes red.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VDE = ROOT / "build_scripts/checks/verify-desktop-experience.sh"


def _run(root: Path, os_release: str) -> subprocess.CompletedProcess[str]:
    (root / "etc").mkdir(parents=True)
    (root / "etc/os-release").write_text(os_release)
    text = VDE.read_text()
    helpers = text[text.index("# contract-helpers: begin") : text.index("# contract-helpers: end")]
    script = f'set -euo pipefail\n{helpers}\nreport_fail() {{ echo "FAIL $1"; }}\ncheck_rpak_runtime'
    return subprocess.run(
        ["bash", "-c", script],
        env={"PATH": "/usr/bin:/bin", "TUNAOS_RPAK_ROOT": str(root)},
        text=True,
        capture_output=True,
        check=True,
    )


def test_icefish_is_not_failed_for_lacking_rpak(tmp_path):
    out = _run(tmp_path, 'ID=nixos\nVARIANT_ID="icefish"\n').stdout
    assert "FAIL" not in out
    assert "rpak unsupported" in out


@pytest.mark.parametrize("os_id", ["fedora", '"almalinux"', "arch", "debian"])
def test_other_bases_still_owe_rpak(tmp_path, os_id):
    out = _run(tmp_path, f"ID={os_id}\n").stdout.splitlines()
    assert out == ["FAIL rpak_not_found", "FAIL rpak_contract_missing"]


def test_runtime_flow_calls_the_check():
    assert "\n\tcheck_rpak_runtime\n" in VDE.read_text()
