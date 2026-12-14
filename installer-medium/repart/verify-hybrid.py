#!/usr/bin/env python3
"""Check the GPT and El Torito halves of a hybrid installer medium (tunaOS#4913).

Usage:
    verify-hybrid.py --esp-type UUID --sfdisk-json FILE --el-torito-report FILE

The El Torito UEFI image has to be the ESP, not a truncated copy: the firmware
reads the live kernel and initrd from it on a CD boot. xorriso reports El
Torito LBAs and block counts in 2048-byte ISO sectors; sfdisk reports the GPT
in the device's logical sectors. A sector count of zero or one means the image
runs to the end of the medium (UEFI specification).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ISO_SECTOR = 2048


def esp_bytes(table, esp_type):
    """(start, length) of the one ESP in an sfdisk --json report, in bytes."""
    pt = table["partitiontable"]
    if pt.get("label") != "gpt":
        raise ValueError(f"partition table is {pt.get('label')!r}, USB boots need gpt")
    sector = int(pt.get("sectorsize", 512))
    esps = [p for p in pt.get("partitions", ()) if p.get("type", "").upper() == esp_type.upper()]
    if not esps:
        raise ValueError("no EFI System partition in the GPT")
    if len(esps) > 1:
        raise ValueError(
            f"{len(esps)} EFI System partitions in the GPT; the El Torito image is ambiguous"
        )
    esp = esps[0]
    return int(esp["start"]) * sector, int(esp["size"]) * sector


def el_torito_uefi_bytes(report):
    """(start, length) of the first UEFI El Torito boot image, in bytes.

    The firmware uses the catalog's ``Ldsiz`` sector count from the
    ``boot img`` line, not xorriso's ``img blks`` line: xorriso computes the
    latter from the medium and prints the same value even after Ldsiz is
    deliberately changed. A Ldsiz of zero or one means "to the end of the
    medium" (UEFI specification), for which the length is None.
    """
    boot = re.search(
        r"^El Torito boot img\s*:\s*\d+\s+UEFI\s+"
        r"\S+\s+\S+\s+\S+\s+\S+\s+(\d+)\s+(\d+)\s*$",
        report,
        re.MULTILINE | re.IGNORECASE,
    )
    if not boot:
        raise ValueError("no UEFI El Torito boot image; CD boots would fail")
    blocks, lba = int(boot.group(1)), int(boot.group(2))
    return lba * ISO_SECTOR, (blocks * ISO_SECTOR if blocks > 1 else None)


def verify(table, report, esp_type):
    """Raise ValueError unless the UEFI El Torito image holds the whole ESP."""
    esp_start, esp_size = esp_bytes(table, esp_type)
    boot_start, boot_size = el_torito_uefi_bytes(report)
    if boot_start != esp_start:
        raise ValueError(
            f"the El Torito image starts at byte {boot_start}, the ESP at {esp_start}: "
            "the CD boot image must be the ESP"
        )
    if boot_size is not None and boot_size < esp_size:
        raise ValueError(
            f"the El Torito image is {boot_size} bytes, the ESP is {esp_size}: "
            "a truncated boot image would lose the live kernel or initrd"
        )
    return esp_start, esp_size, boot_size


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--esp-type", required=True)
    parser.add_argument("--sfdisk-json", required=True, type=Path)
    parser.add_argument("--el-torito-report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        table = json.loads(args.sfdisk_json.read_text())
        esp_start, esp_size, boot_size = verify(
            table, args.el_torito_report.read_text(), args.esp_type
        )
    except (KeyError, json.JSONDecodeError, ValueError) as exc:
        print(f"verify-hybrid: {exc}", file=sys.stderr)
        return 1
    extent = "the rest of the medium" if boot_size is None else f"{boot_size} bytes"
    print(
        f"verify-hybrid: the UEFI El Torito image holds the full ESP "
        f"({esp_size} bytes at {esp_start}; boot image extends over {extent})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
