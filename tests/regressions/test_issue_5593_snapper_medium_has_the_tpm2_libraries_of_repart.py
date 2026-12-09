"""tunaOS#5593: the Snapper medium gives fishermand's systemd-repart the TPM2
libraries it dlopen()s.

snapper:gnome failed at the partition step in every run (47576303362,
48206376855, 48214067693): "systemd-repart failed: ... Informing kernel about
changed partitions...". The tpm2_luks install runs repart with
Encrypt=key-file+tpm2. repart dlopen()s libtss2-esys, -rc, -mu and
-tcti-device.so.0, and the core26-desktop base has none of them. repart stopped
before it wrote the table. Its error path rescans the disk after it prints the
reason, so the last line was the rescan.

Falsification: on the unfixed snapper/medium-payload.sh no libtss2 package is
installed or copied, and no fishermand drop-in names the private library
directory, so each test fails.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / "snapper/medium-payload.sh"
# The sonames systemd's tpm2-util.c dlopen()s, and the Ubuntu 26.04 package
# of each (apt-cache search, docker.io/library/ubuntu:resolute).
DLOPENED = {
    "libtss2-esys.so.0": "libtss2-esys-3.0.2-0t64",
    "libtss2-rc.so.0": "libtss2-rc0t64",
    "libtss2-mu.so.0": "libtss2-mu-4.0.1-0t64",
    "libtss2-tcti-device.so.0": "libtss2-tcti-device0t64",
}


def script():
    return PAYLOAD.read_text()


def shell_value(name):
    """The value of NAME="..." assigned in the script."""
    m = re.search(rf'^{name}="([^"]*)"', script(), re.M)
    assert m, f"{name} is not assigned"
    return m.group(1).split()


def test_the_payload_installs_and_copies_each_dlopened_tpm2_library():
    tss2 = shell_value("TSS2")
    for soname, pkg in DLOPENED.items():
        assert pkg in tss2, f"{soname}: {pkg} is not installed"
    text = script()
    # Installed before the copy loop reads dpkg, and added to its roots.
    install = text.index("apt-get install -y --no-install-recommends ${TSS2}")
    assert install < text.index('for pkg in ${closure}; do')
    assert 'roots="${roots} ${TSS2}"' in text
    # The build fails when a soname ends up nowhere.
    for soname in DLOPENED:
        assert soname in text[text.index("for lib in libtss2"):]


def test_fishermand_gets_the_private_library_directory(tmp_path):
    text = script()
    private = re.search(r"^PRIVATE=(\S+)$", text, re.M).group(1)
    # Run the drop-in heredoc on its own, as the script writes it.
    start = text.index('install -D -m 0644 /dev/stdin "${OUT}/usr/lib/systemd/system/fishermand.service.d/')
    end = text.index("\nUNIT", start) + len("\nUNIT")
    snippet = f'OUT="{tmp_path}"; PRIVATE={private}\n' + text[start:end] + "\n"
    subprocess.run(["bash", "-c", snippet], check=True)
    dropins = list((tmp_path / "usr/lib/systemd/system/fishermand.service.d").glob("*.conf"))
    assert len(dropins) == 1
    body = dropins[0].read_text()
    assert "[Service]" in body
    assert f"Environment=LD_LIBRARY_PATH={private}" in body


def test_medium_fishermand_keeps_the_drop_in_library_path(tmp_path):
    # Snapper mounts the sysext (no merge). The launcher puts the sysext's own
    # library directory first and keeps the drop-in's directory after it.
    raw = tmp_path / "sysroot/state/os/default/var/lib/extensions/medium-sysinstall.raw"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"x")
    mount = tmp_path / "mount"
    mount.write_text(
        "#!/bin/sh\nfor last; do :; done\n"
        'mkdir -p "$last/usr/libexec/medium-sysinstall" "$last/usr/lib64/medium-sysinstall"\n'
        'printf "#!/bin/sh\\n" >"$last/usr/libexec/medium-sysinstall/systemd-repart"\n'
        'chmod +x "$last/usr/libexec/medium-sysinstall/systemd-repart"\n')
    mount.chmod(0o755)
    daemon = tmp_path / "fishermand"
    daemon.write_text(f'#!/bin/sh\necho "$LD_LIBRARY_PATH" >{tmp_path}/ldpath\n')
    daemon.chmod(0o755)
    mnt = tmp_path / "mnt"
    private = re.search(r"^PRIVATE=(\S+)$", script(), re.M).group(1)
    r = subprocess.run(
        [str(ROOT / "installer-medium/live/usr/libexec/medium-fishermand")],
        env={"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": private,
             "MEDIUM_FISHERMAND_BIN": str(daemon), "MEDIUM_MOUNT": str(mount),
             "MEDIUM_SYSINSTALL_DIR": str(tmp_path / "absent"), "MEDIUM_SYSEXT_MOUNT": str(mnt),
             "MEDIUM_VAR_EXTENSIONS": str(tmp_path / "no-var"),
             "MEDIUM_SYSROOT": str(tmp_path / "sysroot"), "MEDIUM_CMDLINE": "/dev/null"},
        capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "ldpath").read_text().strip().split(":") == [f"{mnt}/usr/lib64/medium-sysinstall", private]
