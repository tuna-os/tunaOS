"""tunaOS#5193: the E2E runtime checks must not run on a user's boot.

A live stick of grouper:xfce, written by the Media Writer and booted in QEMU
on 2026-11-29 with no harness, printed the CI block on its console:
`e2e-runtime-checks[945]: # AGENT: this output is the guest serial console
...` and `TUNAOS_INSTALL_CHECKS_RESULT pass=15 fail=1 desktop=xfce`. The
checks were a second ExecStart of tunaos-desktop-contract.service, which runs
on every boot.

The checks now have their own unit, tunaos-e2e-runtime-checks.service. It
runs only when the boot has the system credential or the kernel argument
tunaos.e2e. scripts/iso-e2e.sh passes the credential on every QEMU boot and
scripts/corral-boot-gate.sh passes the argument, so both harnesses that read
TUNAOS_INSTALL_CHECKS_RESULT still get it.

Falsification: behavioural for the unit — the test runs the real installer
(build_scripts/install-e2e-runtime-checks.sh) into a scratch root and asks
`systemd-analyze condition` to judge the unit's conditions on this host,
which has no tunaos.e2e. Drop the conditions and they no longer fail (test
fails). Structural for the wiring: put the checks back in the contract unit,
or remove E2E_CREDENTIAL_ARGS from one QEMU launch, or remove
`--karg tunaos.e2e` from the corral gate, and the matching test fails.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "build_scripts" / "install-e2e-runtime-checks.sh"
DESKTOP_SCRIPTS = (
    ROOT / "build_scripts" / "desktop" / "install-desktop.sh",
    ROOT / "build_scripts" / "desktop" / "configure-desktop-runtime.sh",
)
ISO_E2E = ROOT / "scripts" / "iso-e2e.sh"
CORRAL_GATE = ROOT / "scripts" / "corral-boot-gate.sh"
PRESET = ROOT / "system_files/usr/lib/systemd/system-preset/50-tunaos.preset"
UNIT = "tunaos-e2e-runtime-checks.service"


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    dest = tmp_path_factory.mktemp("root")
    env = dict(os.environ, TUNAOS_BUILD_CONTEXT=str(ROOT), TUNAOS_E2E_CHECKS_DEST=str(dest))
    subprocess.run(["bash", str(INSTALLER), "xfce"], check=True, env=env, capture_output=True)
    return dest


def _unit_text(root: Path) -> str:
    return (root / "usr/lib/systemd/system" / UNIT).read_text(encoding="utf-8")


def _conditions(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("Condition")]


def test_the_installer_writes_a_unit_that_runs_the_checks(installed: Path) -> None:
    text = _unit_text(installed)
    assert "ExecStart=-/usr/libexec/tunaos/e2e-runtime-checks xfce" in text
    assert (installed / "usr/libexec/tunaos/e2e-runtime-checks").is_file()
    wants = installed / "etc/systemd/system/graphical.target.wants" / UNIT
    assert wants.is_symlink()


def test_the_unit_is_gated_on_the_harness_marker_alone(installed: Path) -> None:
    # Either marker is enough, and nothing else may gate it: a third
    # condition would silently drop the checks from a harness boot too.
    assert sorted(_conditions(_unit_text(installed))) == [
        "ConditionCredential=|tunaos.e2e",
        "ConditionKernelCommandLine=|tunaos.e2e",
    ]


def test_the_unit_does_not_start_on_a_boot_without_the_harness(installed: Path) -> None:
    # The test host (a developer machine or CI runner) boots with neither
    # marker, exactly like a user's machine.
    assert "tunaos.e2e" not in Path("/proc/cmdline").read_text(encoding="utf-8")
    conditions = _conditions(_unit_text(installed))
    assert conditions, "the unit has no conditions, so it runs on every boot"
    result = subprocess.run(
        ["systemd-analyze", "condition", *conditions],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "Conditions failed" in result.stdout + result.stderr


@pytest.mark.parametrize("script", DESKTOP_SCRIPTS, ids=lambda p: p.name)
def test_the_desktop_contract_no_longer_runs_the_checks(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    contract = re.search(
        r"cat >/usr/lib/systemd/system/tunaos-desktop-contract\.service <<EOF\n(.*?)\nEOF\n",
        text,
        re.S,
    )
    assert contract, f"{script.name}: desktop contract unit not found"
    assert "e2e-runtime-checks" not in contract.group(1)
    assert "build_scripts/install-e2e-runtime-checks.sh" in text


def test_the_preset_keeps_the_unit_enabled_after_first_boot() -> None:
    assert f"enable {UNIT}" in PRESET.read_text(encoding="utf-8").splitlines()


def test_every_iso_e2e_qemu_boot_carries_the_credential() -> None:
    text = ISO_E2E.read_text(encoding="utf-8")
    assert re.search(
        r'^E2E_CREDENTIAL_ARGS=\(-smbios "type=11,value=io\.systemd\.credential:tunaos\.e2e=1"\)$',
        text,
        re.M,
    )
    lines = text.splitlines()
    launches = [
        i
        for i, line in enumerate(lines)
        if re.match(r'^\s*"\$QEMU"(\s|$)', line) and "-device help" not in line
    ]
    assert len(launches) >= 6, "fewer QEMU launches than expected; update this test"
    for i in launches:
        # The launch command, up to the line that does not continue.
        end = i
        while lines[end].rstrip().endswith("\\"):
            end += 1
        command = "\n".join(lines[i : end + 1])
        assert '"${E2E_CREDENTIAL_ARGS[@]}"' in command, f"iso-e2e.sh:{i + 1} boots without tunaos.e2e"


def test_the_corral_gate_passes_the_kernel_argument() -> None:
    assert re.search(r"^\s*--karg tunaos\.e2e$", CORRAL_GATE.read_text(encoding="utf-8"), re.M)


def test_the_contract_marker_tells_the_harness_the_unit_is_there() -> None:
    # The harness fails, not skips, a boot of an image whose contract marker
    # says e2e_checks=installed and that printed no RESULT line
    # (tests/bats/test_iso_e2e.bats and test_corral_boot_gate.bats run that).
    contract = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text(encoding="utf-8")
    assert f"/usr/lib/systemd/system/{UNIT}" in contract
    assert re.search(
        r'echo "TUNAOS_DESKTOP_CONTRACT_OK desktop=\$desktop experience=\$experience e2e_checks=\$e2e_checks"',
        contract,
    )
