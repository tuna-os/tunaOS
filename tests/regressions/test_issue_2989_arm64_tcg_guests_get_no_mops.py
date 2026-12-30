"""tunaOS#2989: an arm64 guest under TCG gets a CPU model without FEAT_MOPS.

`-cpu max` offers the guest FEAT_MOPS, and the kernel then clears memory with
SETP/SETM/SETE. QEMU before 9.1.2 (Ubuntu 24.04 ships 8.2.2) emulates SETM
with an arithmetic underflow, fixed upstream in commit bab209af3503. A memset
can run on past its end and zero guest RAM until it meets a read-only page.
Bonito-rawhide run 51821471137: the niri ISO panicked before readiness, and
kde (both attempts) and cosmic panicked after it. In the niri log a 32 KiB
clear of ffff0000c36f0000 stopped at ffff0000c3d70000, 6.5 MiB past its end.

The boot gate also has to show the panic. `tail ... 2>/dev/null >&2` sends the
text to /dev/null, so the job log had an empty "last 50 lines of serial log".

Falsification: behavioural. The tests run the CPU choice and the tail lines
that are in the scripts. On the unfixed tree the CPU choice prints `max` and
the tail lines print nothing.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ISO_E2E = (ROOT / "scripts/iso-e2e.sh").read_text()


def _iso_e2e_cpu(accel: str, machine: str) -> str:
    block = re.search(r'^CPU_ARG="max"\n.*?^fi$', ISO_E2E, re.M | re.S)
    assert block, "iso-e2e.sh no longer chooses CPU_ARG in one if block"
    return subprocess.run(
        ["bash", "-euc", f'{block.group(0)}\nprintf %s "$CPU_ARG"'],
        env={"ACCEL": accel, "QEMU_MACHINE": machine},
        text=True, capture_output=True, check=True,
    ).stdout


def test_iso_e2e_gives_an_arm64_tcg_guest_no_mops():
    assert _iso_e2e_cpu("tcg", "virt") == "neoverse-n1"


def test_iso_e2e_keeps_the_other_cpu_models():
    assert _iso_e2e_cpu("kvm", "virt") == "host"
    assert _iso_e2e_cpu("kvm", "pc") == "host"
    assert _iso_e2e_cpu("tcg", "pc").startswith("qemu64,")


@pytest.mark.parametrize("script", ["arm64-boot-probe.sh", "hardware-overlay-install-smoke.sh"])
def test_the_arm64_probes_do_not_boot_cpu_max_under_tcg(script):
    text = (ROOT / "scripts" / script).read_text()
    assert not re.search(r"qemu-system-aarch64[^\n]*-cpu max", text)
    assert re.search(r"\bcpu=neoverse-n1$", text, re.M)


def test_the_failed_boot_prints_the_serial_log(tmp_path):
    log = tmp_path / "serial.log"
    log.write_text("Kernel panic - not syncing\n")
    tails = re.findall(r'^\s*(tail -50 "\$SERIAL_LOG".*)$', ISO_E2E, re.M)
    assert len(tails) == 2
    for line in tails:
        proc = subprocess.run(["bash", "-c", line], env={"SERIAL_LOG": str(log), "PATH": "/usr/bin:/bin"},
                              text=True, capture_output=True, check=True)
        assert "Kernel panic" in proc.stderr
