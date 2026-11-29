"""tunaOS#5179: the dnf-path initramfs carries the TPM2 token plugin.

hummingbird:tuna installed fine and then asked for the LUKS passphrase: the
published image's initramfs held systemd-cryptsetup with only the fido2 and
pkcs11 token plugins (dracut's tpm2-tss module is not pulled in by anything).
Falsification: without the drop-in or the check the tests fail.
"""
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[2] / "build_scripts/26-packages-post.sh").read_text()


def test_the_drop_in_names_tpm2_tss_where_the_token_plugin_exists():
    start = SCRIPT.index("libcryptsetup-token-systemd-tpm2.so")
    assert "add_dracutmodules+=" in SCRIPT[start : start + 200] and "tpm2-tss" in SCRIPT[start : start + 200]
    assert "/etc/dracut.conf.d/tpm2.conf" in SCRIPT


def test_the_build_checks_the_initramfs_after_dracut():
    assert SCRIPT.index("/usr/bin/dracut ") < SCRIPT.index("checks/verify-initramfs-tpm2.sh")
