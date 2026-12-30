"""tunaOS#5908: Ventoy refused the hybrid medium in both modes.

The medium was 16795058688 bytes, 512 over a multiple of 2048, and Ventoy
showed "The size of the iso file is invalid. File corrupted ?" (run
51691625326). `pad-sector.sh` pads the image, `build-hybrid.sh` calls it, and
`verify-hybrid.sh`, which runs on every real build, refuses a size that is not
a whole number of CD sectors.

Falsification: the padding and the verification are behavioural (real scripts,
real sfdisk, xorriso stubbed). The wiring in `build-hybrid.sh` is structural,
because a real build needs root and repart: remove the `pad-sector.sh` call, or
move it after `verify-hybrid.sh`, and that test fails.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

REPART = Path(__file__).resolve().parents[2] / "installer-medium/repart"
MIB = 1024 * 1024


def gpt_image(path, size):
    with path.open("wb") as out:
        out.truncate(size)
    subprocess.run(
        ["sfdisk", "--quiet", str(path)], input="label: gpt\nstart=2048, size=4096, type=U\n",
        text=True, check=True,
    )
    return path


def verify(tmp_path, image):
    stub = tmp_path / "bin/xorriso"
    stub.parent.mkdir(exist_ok=True)
    stub.write_text("#!/bin/sh\necho 'El Torito boot img :   1  UEFI'\n")
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}"}
    return subprocess.run(
        [str(REPART / "verify-hybrid.sh"), str(image)], env=env, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize(("extra", "accepted"), [(0, True), (512, False), (1536, False)])
def test_verify_hybrid_refuses_a_part_of_a_cd_sector(tmp_path, extra, accepted):
    result = verify(tmp_path, gpt_image(tmp_path / "medium.iso", 16 * MIB + extra))
    assert (result.returncode == 0) is accepted, result.stderr
    if not accepted:
        assert "2048" in result.stderr


def test_the_padded_medium_passes_and_keeps_its_partitions(tmp_path):
    image = gpt_image(tmp_path / "medium.iso", 16 * MIB + 512)
    with image.open("r+b") as out:
        out.seek(32768)
        out.write(b"\x01CD001")
        out.seek(2048 * 512)
        out.write(b"partition data")
    subprocess.run([str(REPART / "pad-sector.sh"), str(image)], check=True)
    data = image.read_bytes()
    assert len(data) == 16 * MIB + 2048
    # The backup header is in the last sector, and the primary names it.
    assert data[-512:-504] == b"EFI PART"
    assert int.from_bytes(data[512 + 32 : 512 + 40], "little") == len(data) // 512 - 1
    # The ISO 9660 descriptor (CD boot) and the partitions (USB boot) stay.
    assert data[32768:32774] == b"\x01CD001"
    assert data[2048 * 512 :].startswith(b"partition data")
    assert verify(tmp_path, image).returncode == 0
    # An aligned image is left alone.
    subprocess.run([str(REPART / "pad-sector.sh"), str(image)], check=True)
    assert image.read_bytes() == data


def test_a_real_build_pads_the_medium_before_it_verifies_it():
    script = (REPART / "build-hybrid.sh").read_text()
    # The real build is what follows the dry-run branch.
    real = script.split("exit 0\nfi\n", 1)[1]
    calls = re.findall(r'^"\$\{HERE\}/(pad-sector|verify-hybrid)\.sh" "\$\{OUT\}"$', real, re.MULTILINE)
    assert calls == ["pad-sector", "verify-hybrid"]
