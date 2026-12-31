"""tunaOS#5245: the Icefish machine ID is a file persisted under /var.

The maintainer ruled out `systemd.machine_id=firmware`: many boards ship
duplicate or empty product UUIDs. This holds the flake wiring and the record in
docs/NIXOS-UPSTREAM-GAPS.md. icefish/tests/install-boot.nix proves in a VM that
the ID survives a reboot.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "icefish/modules/icefish-base.nix").read_text()
GAPS = (ROOT / "docs/NIXOS-UPSTREAM-GAPS.md").read_text()
PERSISTED = "/var/lib/${brand.id}/machine-id"


def test_etc_machine_id_links_to_the_file_under_var():
    block = re.search(r"environment\.etc\.machine-id = lib\.mkForce \{(.*?)\};", BASE, re.S)
    assert block, "icefish-base.nix sets no environment.etc.machine-id"
    assert f'source = "{PERSISTED}";' in block[1]
    assert 'mode = "symlink";' in block[1]


def test_the_initrd_creates_the_file_only_when_it_is_missing():
    assert 'id="$r/var/lib/${brand.id}/machine-id"' in BASE
    assert 'if [ ! -s "$id" ]; then' in BASE


def test_no_module_takes_the_machine_id_from_firmware():
    for module in (ROOT / "icefish").rglob("*.nix"):
        assert "systemd.machine_id=" not in module.read_text(), module


def test_the_gap_page_records_the_decision():
    assert not re.search(r"^## Open decision", GAPS, re.M)
    assert PERSISTED.replace("${brand.id}", "icefish") in GAPS
