import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALL_BOOT = ROOT / "icefish/tests/install-boot.nix"


def test_apparmor_gate_exercises_disk_install_operations_under_fishermand():
    text = INSTALL_BOOT.read_text()
    medium_test = re.search(
        r"\$\{lib\.optionalString\s+\(mediumPayload != null\)\s+''(?P<body>.*?)''\}",
        text,
        re.S,
    )
    assert medium_test, "missing medium-only AppArmor test"
    body = medium_test.group("body")

    assert "aa-exec -p fishermand --" in body
    assert 'test "$label" = "fishermand (enforce)"' in body
    for operation in ("sfdisk", "mkfs.ext4", "mount ", "cp /etc/os-release"):
        assert operation in body, f"missing confined install operation: {operation}"
    assert re.search(r"t\.assertEqual\(disk_rc,\s*0", body), (
        "the AppArmor gate must fail if the disk operation smoke test fails"
    )
