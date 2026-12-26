"""tunaOS#6314: wolffish ships linux-firmware from the TunaOS wolfi repository.

tuna-os/tunaos-packages wolfi/recipes/linux-firmware.yaml builds one
`linux-firmware` package (zstd-compressed under /usr/lib/firmware, amd-ucode/
uncompressed) that replaces the Chainguard `extras` splits. The recipe changes
nothing until the base stage installs it from the digest-pinned repository
published by wolfi-publish run 51934676640.

Falsification: drop linux-firmware from the base stage's apk add, or
reintroduce an `extras` repository, and a test fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLISHED_DIGEST = "sha256:36e5f173dc82f6e097cd2dd944e82f2e9f7f82736a9e77a71f999f28e3fffee8"


def _base_stage():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    start = text.index(" AS base\n")
    return text[start : start + text[start + 1 :].index("\nFROM ") + 1]


def test_base_stage_installs_the_single_linux_firmware_package():
    stage = _base_stage()
    assert re.search(r"\blinux-firmware\b(?!-)", stage), stage
    assert not re.search(r"linux-firmware-\w", stage)
    assert "extras" not in stage


def test_wolfi_repository_pin_is_the_run_that_published_linux_firmware():
    text = (ROOT / "image-versions.yaml").read_text(encoding="utf-8")
    block = text[text.index("name: wolfi-packages") :].split("\n\n")[0]
    assert PUBLISHED_DIGEST in block


def test_base_stage_asserts_firmware_layout_at_build_time():
    stage = _base_stage()
    for check in (
        "test -d /usr/lib/firmware;",
        "find /usr/lib/firmware -type f -name '*.zst'",
        "test -d /usr/lib/firmware/amd-ucode;",
        "find /usr/lib/firmware/amd-ucode -type f ! -name '*.zst'",
        "find /usr/lib/firmware/amd-ucode -name '*.bin.zst'",
    ):
        assert check in stage, check


def test_amd_ucode_check_allows_the_compressed_readme():
    # `make install-zst` compresses amd-ucode/README too, so the published
    # package ships amd-ucode/README.zst next to the uncompressed microcode
    # (wolffish:tuna build, run 15:14 UTC 2026-12-26: `test -z .../README.zst`
    # failed the base stage). Only the microcode (*.bin) must stay uncompressed.
    stage = _base_stage()
    assert "find /usr/lib/firmware/amd-ucode -name '*.zst'" not in stage
