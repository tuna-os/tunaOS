"""tunaOS#5414: the Gentoo (guppy) initramfs carries TPM2 support for the LUKS
root.

Image-installer run 47232649155 (guppy:xfce) and 47232639225 (guppy:kde): the
installer enrolled the TPM, but the installed system asked for the disk
passphrase (stage 4), and after `bootc switch` the reboot stopped at the same
prompt (stage 7). The published initramfs was built with `--omit "tpm2-tss
pcsc"` and a drop-in with the same omit, because the image had no `tpm2`
binary, which dracut's tpm2-tss check() requires. It held systemd-cryptsetup
but no libtss2 and no libcryptsetup-token-systemd-tpm2.so.

Falsification: restoring tpm2-tss to the drop-in or to either dracut command
line, dropping app-crypt/tpm2-tools, or dropping either verifier call fails a
test.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = (ROOT / "Containerfile.gentoo").read_text()
CODE = "\n".join(
    line for line in CONTAINERFILE.splitlines() if not line.lstrip().startswith("#")
)


def test_tpm2_tss_is_never_omitted():
    omits = re.findall(r"omit_dracutmodules\+?=\"([^\"]*)\"|--omit\s+(\"[^\"]*\"|\S+)", CODE)
    assert len(omits) == 3, "the drop-in and both dracut runs keep the pcsc omit"
    for conf, cmd in omits:
        assert "pcsc" in conf + cmd
        assert "tpm2-tss" not in conf + cmd


def test_the_userspace_the_module_requires_is_installed():
    # dracut's 73tpm2-tss check() is `require_binaries tpm2`, and
    # dracut-config.sh requests the module only when tpm2_pcrread exists.
    assert re.search(r"(^|\s)app-crypt/tpm2-tools(\s|\\|$)", CODE)
    assert "command -v tpm2_pcrread" in CODE
    assert CODE.count("bootc/dracut-config.sh") == 2


def test_both_dracut_runs_fail_without_the_token_plugin():
    assert CODE.count("checks/verify-initramfs-tpm2.sh") == 2
