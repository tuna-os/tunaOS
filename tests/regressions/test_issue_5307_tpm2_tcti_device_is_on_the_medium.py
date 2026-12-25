"""tunaOS#5307: the medium and the openSUSE image need the TPM device TCTI.

Image installer run 46817427081 (sailfin:gnome) and 46817453360 (sailfin:kde)
failed at the partition step: `systemd-repart failed: exit status 1:
Informing kernel about changed partitions...`. The debug log of repart on the
medium (run 46832602750) shows the cause:

    Shared library 'libtss2-tcti-device.so.0' is not available
    TPM TCTI driver not available.
    ERRNO=65 EXIT_STATUS=1

systemd loads libtss2-tcti-device.so.0 with dlopen(), so no package declares
it. openSUSE's tpm2.0-tools pulls in libtss2-esys0, -mu0, -rc0 and -tctildr0
but not libtss2-tcti-device0 (`zypper info --requires tpm2.0-tools`, Tumbleweed
2026-12-02).

Two fixes: Containerfile.opensuse installs libtss2-tcti-device0 and checks
that the initramfs has the library, and the medium's live layer installs the
TCTI when the cell image has none (installer-medium/live-tpm2-tcti.sh), before
it builds the initramfs again.

Falsification: behavioural for the script. It runs on a scratch root with a
recording zypper. Without the install, or with an install that leaves no
library, the test fails. Structural for the wiring: remove the package from
Containerfile.opensuse, the initramfs check, or the RUN before the dracut step
of Containerfile.live, and the matching test fails.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/live-tpm2-tcti.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"
OPENSUSE = ROOT / "Containerfile.opensuse"
LIB = "usr/lib64/libtss2-tcti-device.so.0"


def _code(path: Path) -> str:
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def fake_zypper(tmp_path: Path, root: Path, creates_lib: bool) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "zypper.log"
    mkdir = shutil.which("mkdir")
    make = f'{mkdir} -p "{root}/usr/lib64" && : > "{root}/{LIB}"' if creates_lib else ":"
    (bindir / "zypper").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\ncase "$*" in *install*) {make} ;; esac\n')
    (bindir / "zypper").chmod(0o755)
    return bindir


def run(root: Path, bindir: Path) -> subprocess.CompletedProcess:
    # Only the fake package manager on PATH: the zypper branch needs no other
    # program, and the host's own apt-get must not answer.
    return subprocess.run(
        [shutil.which("bash"), str(SCRIPT)],
        env={"PATH": str(bindir), "TCTI_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_zypper_image_without_the_tcti_gets_it(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    done = run(root, fake_zypper(tmp_path, root, creates_lib=True))
    assert done.returncode == 0, done.stdout + done.stderr
    installs = [line.split() for line in (tmp_path / "zypper.log").read_text().splitlines() if "install" in line]
    assert installs and "libtss2-tcti-device0" in installs[0]
    assert (root / LIB).exists()


def test_an_install_that_leaves_no_tcti_fails_the_build(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert run(root, fake_zypper(tmp_path, root, creates_lib=False)).returncode != 0


def test_an_image_with_the_tcti_installs_nothing(tmp_path):
    root = tmp_path / "root"
    (root / "usr/lib64").mkdir(parents=True)
    (root / LIB).write_text("")
    assert run(root, fake_zypper(tmp_path, root, creates_lib=True)).returncode == 0
    assert not (tmp_path / "zypper.log").exists()


def test_the_live_layer_installs_the_tcti_before_it_builds_the_initramfs():
    text = _code(LIVE)
    last_stage = text[text.rindex("\nFROM ${SOURCE_IMAGE}") :]
    m = re.search(r"^COPY live-tpm2-tcti\.sh (\S+)\nRUN .*\1", last_stage, flags=re.M)
    assert m, "the last stage of Containerfile.live must run live-tpm2-tcti.sh"
    assert m.start() < last_stage.index("dracut --force"), "the TCTI must be installed before the initramfs build"


def test_the_opensuse_image_installs_the_tcti_and_checks_the_initramfs():
    code = _code(OPENSUSE)
    assert re.search(r"zypper install -y(?: --\S+)*\s*\\?\n(?:.*\\\n)*?.*\blibtss2-tcti-device0\b", code)
    assert re.search(r"for path in [^;]*\blibtss2-tcti-device\.so\b[^;]*; do", code)


def test_a_wolfi_image_without_the_tcti_gets_it_from_apk(tmp_path):
    # wolffish:cosmic's medium build stopped at "no package manager that this
    # script knows" (image-installer run 47841481001). Wolfi's tpm2-tss ships
    # /usr/lib/libtss2-tcti-device.so.0.
    root = tmp_path / "root"
    root.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "apk.log"
    mkdir = shutil.which("mkdir")
    (bindir / "apk").write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\n'
        f'case "$*" in *add*) {mkdir} -p "{root}/usr/lib" && : > "{root}/usr/lib/libtss2-tcti-device.so.0" ;; esac\n')
    (bindir / "apk").chmod(0o755)
    done = run(root, bindir)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "tpm2-tss" in log.read_text().split()
    assert (root / "usr/lib/libtss2-tcti-device.so.0").exists()
