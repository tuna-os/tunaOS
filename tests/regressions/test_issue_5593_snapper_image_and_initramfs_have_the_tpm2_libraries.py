"""tunaOS#5593: the Snapper image and its initramfs have the TPM2 libraries
systemd dlopen()s.

snapper:gnome failed every install at the partition step (runs 47576303362,
48206376855, 48214067693): "systemd-repart failed: ... Informing kernel about
changed partitions...". The tpm2_luks install runs repart with
Encrypt=key-file+tpm2. repart dlopen()s libtss2-esys, -rc, -mu and
-tcti-device.so.0, and the core26-desktop base has none of them. repart
stopped before it wrote the table. Its error path rescans the disk after it
prints the reason, so the last line was the rescan. A local run in
ghcr.io/tuna-os/snapper:gnome with the pinned repart and a vTPM failed with
"Shared library 'libtss2-esys.so.0' is not available". The same run with the
four libraries wrote the table.

The installed system needs the same libraries to unlock its root. The
initramfs omitted dracut's tpm2-tss module and had no systemd-cryptsetup.
This is the wolffish failure of #5354.

Falsification: on the unfixed tree, payload.sh carries no libtss2, the tools
stage installs none, and the dracut config omits tpm2-tss. Each test below
fails there.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = ROOT / "snapper/Containerfile"
PAYLOAD = ROOT / "snapper/payload.sh"
EXTRACT = ROOT / "snapper/extract-kernel.sh"
LIBS = ("libtss2-esys.so.0", "libtss2-rc.so.0", "libtss2-mu.so.0", "libtss2-tcti-device.so.0")
# The Ubuntu 26.04 package of each soname (apt-cache search,
# docker.io/library/ubuntu:resolute).
PACKAGES = (
    "libtss2-esys-3.0.2-0t64",
    "libtss2-rc0t64",
    "libtss2-mu-4.0.1-0t64",
    "libtss2-tcti-device0t64",
)


def tools_install():
    text = CONTAINERFILE.read_text()
    stage = re.sub(r"\\\n", " ", text[text.index("AS tools\n") : text.index("AS initramfs\n")])
    return next(line for line in stage.splitlines() if "apt-get install" in line).split()


def test_the_tools_stage_installs_the_tpm2_userspace():
    words = tools_install()
    # payload.sh copies only installed packages (dpkg -s), and dracut takes
    # the initramfs pieces from this stage.
    for pkg in (*PACKAGES, "systemd-cryptsetup", "cryptsetup-bin", "dmsetup", "tpm2-tools"):
        assert pkg in words, pkg


def test_the_payload_carries_libtss2_into_the_image():
    text = PAYLOAD.read_text()
    tss2 = re.search(r'^TSS2="([^"]*)"', text, re.MULTILINE).group(1).split()
    assert set(PACKAGES) <= set(tss2)
    carry = re.search(r'^CARRY="([^"]*)"', text, re.MULTILINE).group(1)
    assert "${TSS2}" in carry


def run_payload_check(tmp_path, have):
    text = PAYLOAD.read_text()
    snippet = text[text.index("# The image must hold") : text.index('echo "payload done"')]
    t, out = tmp_path / "base", tmp_path / "out"
    for lib in have:
        p = out / "usr/lib/x86_64-linux-gnu" / lib
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("")
    (t / "usr").mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        ["bash", "-c", f'T="{t}"; OUT="{out}"\n{snippet}'],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_payload_build_fails_without_a_tpm2_library(tmp_path):
    assert run_payload_check(tmp_path / "all", LIBS).returncode == 0
    r = run_payload_check(tmp_path / "some", LIBS[1:])
    assert r.returncode != 0
    assert LIBS[0] in r.stderr


def dracut_conf():
    text = EXTRACT.read_text()
    start = text.index("cat >/etc/dracut.conf.d/90-snapper.conf <<'EOF'\n")
    return text[start : text.index("\nEOF\n", start)]


def test_the_initramfs_takes_the_luks_and_tpm2_modules():
    conf = dracut_conf()
    added = re.search(r'^add_dracutmodules\+="([^"]*)"', conf, re.MULTILINE).group(1).split()
    omitted = re.search(r'^omit_dracutmodules\+="([^"]*)"', conf, re.MULTILINE).group(1).split()
    for module in ("crypt", "systemd-cryptsetup", "tpm2-tss"):
        assert module in added and module not in omitted, module


def test_the_initramfs_build_checks_the_unlock_pieces(tmp_path):
    text = EXTRACT.read_text()
    assert "COPY build_scripts/checks/verify-initramfs-tpm2.sh" in CONTAINERFILE.read_text()
    assert re.search(r"^/usr/local/bin/verify-initramfs-tpm2\.sh ", text, re.MULTILINE)
    # Run the listing check against a listing without one library.
    loop = text[text.index("for want in systemd-cryptsetup") :]
    loop = loop[: loop.index("\ndone\n") + len("\ndone\n")]
    listing = tmp_path / "initrd.list"
    full = [
        "usr/lib/systemd/systemd-cryptsetup",
        *(f"usr/lib/x86_64-linux-gnu/{lib}" for lib in LIBS),
    ]
    for lines, ok in ((full, True), (full[:-1], False)):
        listing.write_text("".join(f"-rwxr-xr-x 1 root root 1 Jan 1 00:00 {p}\n" for p in lines))
        r = subprocess.run(
            ["bash", "-c", loop.replace("/tmp/initrd.list", str(listing))],
            capture_output=True,
            text=True,
            check=False,
        )
        assert (r.returncode == 0) == ok, r.stderr
