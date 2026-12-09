"""tunaOS#5354: the installed wolffish asked for the LUKS passphrase.

wolffish:cosmic image-installer run 47905867282 passed install and first-boot
setup, then failed stage unlock on both lanes: "the installed system asked for
the disk passphrase". Wolfi has tpm2-tss but no tpm2-tools, so dracut-config.sh
omitted dracut's tpm2-tss module (its check needs `tpm2`), and the base image
had no libtss2 at all: the initramfs held the pkcs11 token plugin but not the
TPM2 one.

Containerfile.wolfi now installs tpm2-tss and runs verify-initramfs-tpm2.sh.
Where no tpm2_pcrread exists but the token plugin and libtss2 libraries do,
dracut-config.sh names them as install_items, and Containerfile.wolfi checks
that the initramfs holds the four libtss2 libraries systemd dlopen()s (a local
build with only the plugin named had no esys or rc).

Falsification: drop the install_items branch, the check call or the library
check and a test fails.
"""

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "build_scripts/bootc/dracut-config.sh"
CHECK = ROOT / "build_scripts/checks/verify-initramfs-tpm2.sh"
LIBS = ("libtss2-esys.so.0", "libtss2-rc.so.0", "libtss2-mu.so.0", "libtss2-tcti-device.so.0")


def _sysroot(tmp_path: Path, with_tss: bool) -> Path:
    root = tmp_path / "root"
    (root / "usr/lib/modules/7.3.7").mkdir(parents=True)
    (root / "usr/lib/cryptsetup").mkdir(parents=True)
    (root / "usr/lib/cryptsetup/libcryptsetup-token-systemd-tpm2.so").write_text("")
    if with_tss:
        for lib in LIBS:
            (root / "usr/lib" / lib).write_text("")
    return root


def _no_tpm2_tools_path(root: Path) -> str:
    # A PATH without tpm2_pcrread, as on Wolfi, whatever the host has: links
    # to every host tool except tpm2-tools. The tests used to skip on hosts
    # with tpm2_pcrread, which pushed python-skips over its ratchet budget.
    bindir = root.parent / "bin-no-tpm2"
    bindir.mkdir(exist_ok=True)
    for d in ("/usr/bin", "/bin"):
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if name.startswith("tpm2"):
                continue
            link = bindir / name
            if not link.exists() and not link.is_symlink():
                link.symlink_to(os.path.join(d, name))
    return str(bindir)


def _config(root: Path) -> str:
    env = {**os.environ, "TUNAOS_SYSROOT": str(root), "PATH": _no_tpm2_tools_path(root)}
    subprocess.run(["bash", str(CONFIG), "7.3.7"], env=env, check=True, capture_output=True, text=True)
    return (root / "usr/lib/dracut/dracut.conf.d/30-bootc-container-build.conf").read_text()


def test_wolfi_names_the_token_plugin_and_libtss2_without_tpm2_tools(tmp_path):
    conf = _config(_sysroot(tmp_path, with_tss=True))
    items = re.search(r'^install_items\+="([^"]*)"', conf, re.M)
    assert items, conf
    for path in ("/usr/lib/cryptsetup/libcryptsetup-token-systemd-tpm2.so", *(f"/usr/lib/{lib}" for lib in LIBS)):
        assert path in items.group(1).split(), path


def test_no_partial_tpm2_items_without_libtss2(tmp_path):
    conf = _config(_sysroot(tmp_path, with_tss=False))
    assert "libcryptsetup-token-systemd-tpm2.so" not in conf


def test_wolffish_installs_tpm2_tss_and_runs_the_check():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    base = re.sub(r"\\\n", " ", text[text.index("AS base\n"):text.index("AS system\n")])
    install = next(line for line in base.splitlines() if "apk add" in line and "bootc" in line)
    assert re.search(r"\btpm2-tss\b", install)
    assert "verify-initramfs-tpm2.sh" in text
    # The shared check wants the token plugin; the Wolfi build also wants the
    # four libtss2 libraries, because no dracut module installs them there.
    for lib in LIBS:
        assert re.search(rf"\b{re.escape(lib)}\b", text), lib
