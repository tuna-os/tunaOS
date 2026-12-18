"""The hybrid medium's El Torito image must be the whole ESP (tunaOS#4913).

A CD boot cannot see a separate /boot: the firmware reads the live kernel and
initrd from the El Torito image. A medium whose boot image covers only part of
the ESP can pass the old "has a UEFI entry" check and still lose the live
payload. The parser tests use xorriso's measured units (2048-byte ISO blocks);
the integration test writes a real GPT and boot catalog, then runs the shell
verifier with the same sfdisk and xorriso commands that CI runs.
"""

import importlib.util
import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_hybrid", ROOT / "installer-medium/repart/verify-hybrid.py"
)
verify_hybrid = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_hybrid)

ESP_TYPE = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
SCRIPT = ROOT / "installer-medium/repart/verify-hybrid.sh"


def table(start=2048, size=32768, sectorsize=512, label="gpt", esp_type=ESP_TYPE):
    return {
        "partitiontable": {
            "label": label,
            "sectorsize": sectorsize,
            "partitions": [{"start": start, "size": size, "type": esp_type}],
        }
    }


def report(lba=512, blocks=8192, platform="UEFI", index=1):
    return (
        f"El Torito boot img :   {index}  {platform}  y   none  0x0000  0x00  {blocks:6d}  {lba:8d}\n"
        f"El Torito img blks :   {index}  {blocks}\n"
    )


def test_full_esp_is_accepted():
    start, size = 2048 * 512, 16 * 1024 * 1024
    assert verify_hybrid.verify(table(), report(), ESP_TYPE) == (start, size, size)


def test_truncated_or_misplaced_boot_image_is_rejected():
    with pytest.raises(ValueError, match="truncated"):
        verify_hybrid.verify(table(), report(blocks=8191), ESP_TYPE)
    with pytest.raises(ValueError, match="starts at byte"):
        verify_hybrid.verify(table(), report(lba=513), ESP_TYPE)
    with pytest.raises(ValueError, match="no UEFI El Torito"):
        verify_hybrid.verify(table(), report(platform="BIOS"), ESP_TYPE)


def test_non_gpt_and_duplicate_or_missing_esp_are_rejected():
    with pytest.raises(ValueError, match="need gpt"):
        verify_hybrid.verify(table(label="dos"), report(), ESP_TYPE)
    with pytest.raises(ValueError, match="no EFI System"):
        verify_hybrid.verify(
            table(esp_type="0FC63DAF-8483-4772-8E79-3D69D8477DE4"), report(), ESP_TYPE
        )
    two = table()
    two["partitiontable"]["partitions"].append(dict(two["partitiontable"]["partitions"][0]))
    with pytest.raises(ValueError, match="2 EFI System"):
        verify_hybrid.verify(two, report(), ESP_TYPE)


def test_zero_and_one_block_counts_mean_end_of_medium():
    assert verify_hybrid.verify(table(), report(blocks=0), ESP_TYPE)[2] is None
    assert verify_hybrid.verify(table(), report(blocks=1), ESP_TYPE)[2] is None


def test_sector_sizes_are_converted_to_bytes():
    # sfdisk reports 4096-byte logical sectors; xorriso remains in 2048-byte
    # ISO blocks. Equal byte extents must not look different.
    t = table(start=256, size=4096, sectorsize=4096)
    assert verify_hybrid.verify(t, report(lba=512, blocks=8192), ESP_TYPE) == (
        1024 * 1024,
        16 * 1024 * 1024,
        16 * 1024 * 1024,
    )


# ---- a real fixture for the shell verifier ---------------------------------

ISO = 2048
SEC = 512


def both16(value):
    return struct.pack("<H", value) + struct.pack(">H", value)


def both32(value):
    return struct.pack("<I", value) + struct.pack(">I", value)


def record(name, extent, size, directory):
    pad = b"" if len(name) % 2 else b"\0"
    body = (
        b"\0"
        + both32(extent)
        + both32(size)
        + b"\x7e\x0b\x19\0\0\0\0"
        + bytes([2 if directory else 0, 0, 0])
        + both16(1)
        + bytes([len(name)])
        + name
        + pad
    )
    return bytes([len(body) + 1]) + body


def add_eltorito(path, esp_lba, sector_count):
    """Write the ISO9660 descriptors and El Torito catalog sfdisk cannot."""
    data = bytearray(path.read_bytes())
    pvd = bytearray(ISO)
    pvd[:6] = b"\x01CD001"
    pvd[6] = 1
    pvd[8:40] = b" " * 32
    pvd[40:72] = b"TUNAOS MEDIUM".ljust(32, b" ")
    struct.pack_into("<I", pvd, 80, 21)
    struct.pack_into(">I", pvd, 84, 21)
    pvd[120:124] = both16(1)
    pvd[124:128] = both16(1)
    pvd[128:132] = both16(ISO)
    pvd[132:140] = both32(10)
    pvd[156 : 156 + 34] = record(b"\0", 20, 68, True)
    pvd[881] = 1
    data[16 * ISO : 17 * ISO] = pvd

    bootrec = bytearray(ISO)
    bootrec[:6] = b"\x00CD001"
    bootrec[6] = 1
    bootrec[7:39] = b"EL TORITO SPECIFICATION".ljust(32, b"\0")
    struct.pack_into("<I", bootrec, 71, 19)
    data[17 * ISO : 18 * ISO] = bootrec

    term = bytearray(ISO)
    term[:6] = b"\xffCD001"
    term[6] = 1
    data[18 * ISO : 19 * ISO] = term
    root = record(b"\0", 20, 68, True) + record(b"\1", 20, 68, True)
    data[20 * ISO : 20 * ISO + len(root)] = root

    validation = bytearray(32)
    validation[0] = 1
    validation[1] = 0xEF
    validation[30] = 0x55
    validation[31] = 0xAA
    checksum = 0
    for at in range(0, 32, 2):
        checksum = (checksum - struct.unpack_from("<H", validation, at)[0]) & 0xFFFF
    struct.pack_into("<H", validation, 28, checksum)

    initial = bytearray(32)
    initial[0] = 0x88  # bootable
    initial[1] = 0  # no emulation
    struct.pack_into("<H", initial, 6, sector_count)
    struct.pack_into("<I", initial, 8, esp_lba)
    section = bytearray(32)
    section[0] = 0x91  # final section header
    catalog = validation + initial + section
    data[19 * ISO : 19 * ISO + len(catalog)] = catalog
    path.write_bytes(data)


def make_hybrid(path, esp_mib=16, sector_count=8192):
    """A GPT disk with one ESP, then the ISO/El Torito metadata."""
    sfdisk = shutil.which("sfdisk")
    assert sfdisk, "the Unit Tests job installs fdisk"
    with path.open("wb") as image:
        image.truncate((esp_mib + 4) * 1024 * 1024)
    subprocess.run(
        [sfdisk, "--label", "gpt", str(path)],
        input=f'size={esp_mib}MiB, type={ESP_TYPE}, name="EFI-SYSTEM"\n',
        text=True,
        check=True,
        capture_output=True,
    )
    table = json.loads(
        subprocess.run(
            ["sfdisk", "--json", str(path)], text=True, check=True, capture_output=True
        ).stdout
    )
    pt = table["partitiontable"]
    esp = next(p for p in pt["partitions"] if p["type"].upper() == ESP_TYPE)
    esp_lba = int(esp["start"]) * int(pt["sectorsize"]) // ISO
    add_eltorito(path, esp_lba, sector_count)


def test_shell_verifier_accepts_full_esp_and_rejects_truncated(tmp_path):
    """The Unit Tests job installs fdisk and xorriso; a missing tool is a failure."""
    missing = [tool for tool in ("sfdisk", "xorriso") if shutil.which(tool) is None]
    assert not missing, f"missing {missing}: the Unit Tests job installs fdisk and xorriso"
    good = tmp_path / "good.iso"
    make_hybrid(good)
    ok = subprocess.run(
        ["bash", str(SCRIPT), str(good)], check=False, capture_output=True, text=True
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr

    short = tmp_path / "short.iso"
    make_hybrid(short, sector_count=8191)
    bad = subprocess.run(
        ["bash", str(SCRIPT), str(short)], check=False, capture_output=True, text=True
    )
    assert bad.returncode != 0, bad.stdout + bad.stderr
