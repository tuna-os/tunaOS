"""tunaOS#5984: commands in the documentation that cannot work when copied.

`-bios OVMF_CODE.fd` cannot load a split OVMF build (e2e run 45557106112):
the firmware needs a read-only CODE pflash drive and a writable VARS copy.
Images are signed keyless, so `cosign verify --key cosign.pub` rejects them.

Falsification: put `-bios` back in docs/adr/0003-mkosi-co-build-poc.md.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FENCE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```", re.M | re.S)


def commands() -> list[tuple[str, str]]:
    """Each fenced command of the tracked Markdown, with its lines joined."""
    names = subprocess.run(
        ["git", "ls-files", "-z", "*.md", "*.mdx"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    return [
        (name, line)
        for name in names
        if name and (ROOT / name).is_file()
        for block in FENCE.findall((ROOT / name).read_text())
        for line in block.replace("\\\n", " ").splitlines()
    ]


def test_no_documented_qemu_command_loads_split_firmware_with_bios():
    qemu = [(name, line) for name, line in commands() if "qemu-system-x86_64" in line]
    assert qemu, "no QEMU command found, so this test reads nothing"
    assert [c for c in qemu if re.search(r"\s-bios\s", c[1])] == []


def test_a_documented_uefi_vm_has_read_only_code_and_a_writable_vars_copy():
    uefi = [(name, line) for name, line in commands()
            if "qemu-system-x86_64" in line and "OVMF" in line]
    assert uefi, "no UEFI QEMU command found, so this test reads nothing"
    for name, line in uefi:
        assert re.search(r"\s-cpu host\s", line), name
        flash = [d for d in re.findall(r"-drive\s+(\S+)", line) if "if=pflash" in d]
        assert len(flash) == 2, name
        code, variables = flash
        assert "CODE" in code and "readonly=on" in code, name
        assert "VARS" in variables and "readonly=on" not in variables, name
        assert "file=/usr/" not in variables, f"{name}: use a copy, not the system file"


def test_no_documented_image_check_uses_a_public_key_file():
    verify = [(name, line) for name, line in commands() if re.search(r"cosign verify\s", line)]
    assert verify, "no cosign check found, so this test reads nothing"
    assert [c for c in verify if re.search(r"\s--key[\s=]", c[1])] == []
