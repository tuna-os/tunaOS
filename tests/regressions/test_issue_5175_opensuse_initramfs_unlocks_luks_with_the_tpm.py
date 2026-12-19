"""tunaOS#5175 (marlin) and the same defect on sailfin: the openSUSE initramfs
carries TPM2 support for the LUKS root.

The published sailfin:tuna initramfs was built with `--omit 'tpm2-tss pcsc'`:
usr/lib64/cryptsetup held only the fido2 and pkcs11 token plugins and no
libtss2, so a root the installer enrolled with the TPM asks for the passphrase.
dracut's tpm2-tss check() returns 255 (only when requested) and needs the
`tpm2` binary, which tpm2.0-tools ships.

Falsification: restoring tpm2-tss to either omit list, dropping the package, or
dropping the verifier call fails one test each.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = (ROOT / "Containerfile.opensuse").read_text()
CODE = "\n".join(
    line for line in CONTAINERFILE.splitlines() if not line.lstrip().startswith("#")
)


def test_tpm2_tss_is_requested_and_never_omitted():
    assert re.search(r'add_dracutmodules\+=" [^"]*\btpm2-tss\b', CODE)
    omits = re.findall(r"omit_dracutmodules\+?=\"([^\"]*)\"|--omit\s+(\S+|\"[^\"]*\")", CODE)
    assert omits, "the pcsc omit is expected to stay"
    for conf, cmd in omits:
        assert "tpm2-tss" not in conf + cmd


def test_the_userspace_the_module_requires_is_installed():
    assert re.search(r"(^|\s)tpm2\.0-tools(\s|\\|$)", CODE)


def test_the_build_fails_without_the_token_plugin():
    assert "verify-initramfs-tpm2.sh" in CODE
