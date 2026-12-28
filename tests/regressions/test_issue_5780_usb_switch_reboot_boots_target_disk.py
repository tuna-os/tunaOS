"""tunaOS#5780: a USB lane's switch reboot must boot its installed target disk.

The tromso:kde USB lane passed install and desktop status but did not return
after the switch reboot (run 49576158474); CD-ROM passed with the same image
digests. Each lane keeps its own OVMF variable store, and the installed-only
QEMU command did not explicitly prioritize the target disk on a later reboot.

Falsification: this structural test fails while the disk-only QEMU command
does not give the target disk the first boot index.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"
sys.path.insert(0, str(E2E))

import run_e2e


def test_disk_only_vm_prioritizes_the_installed_target_on_reboot(tmp_path):
    command = run_e2e.build_qemu_cmd(
        "medium.iso",
        "target.qcow2",
        tmp_path,
        2222,
        "disk",
        "/usr/share/OVMF/OVMF_CODE.fd",
    )

    target = command.index("file=target.qcow2,format=qcow2,if=none,id=target")
    disk = next(i for i, arg in enumerate(command) if arg.startswith("virtio-blk-pci,drive=target,"))
    assert target < disk
    assert command[disk] == "virtio-blk-pci,drive=target,serial=TARGET,bootindex=0"
