"""tunaOS#5289: the live medium must have a polkit daemon.

Image installer run 46703632252: on grouper:cosmic the installer autostart
exited with `error: Not allowed to query parental controls data for user
1000`, and grouper:xfce logged `org.freedesktop.PolicyKit1 was not provided by
any .service files`. Debian and Ubuntu build flatpak against libmalcontent,
so `flatpak run` asks accounts-daemon, and so polkit, before it starts the
app. ghcr.io/tuna-os/grouper:cosmic, grouper:xfce and flounder:xfce have no
org.freedesktop.PolicyKit1.service (measured 2026-12-02), and the medium
layer installed none.

Containerfile.live now runs installer-medium/live-polkit.sh on the cell base.
The e2e harness also collects ~/.xsession-errors, where an X11 session writes
the output of its autostart programs.

Falsification: behavioural for the script — it runs on a scratch root with no
polkit service and a recording apt-get; without the script (or with an
install that leaves no service file) the test fails. Structural for the
wiring: remove the RUN from the last stage of Containerfile.live, or the
.xsession-errors line from the harness, and the matching test fails.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/live-polkit.sh"
CONTAINERFILE = ROOT / "installer-medium/Containerfile.live"
HARNESS = ROOT / "scripts/installer-e2e/run_e2e.py"
SERVICE = "usr/share/dbus-1/system-services/org.freedesktop.PolicyKit1.service"


def fake_apt(tmp_path: Path, root: Path, creates_service: bool) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "apt.log"
    make = f'mkdir -p "{root}/{os.path.dirname(SERVICE)}" && : > "{root}/{SERVICE}"' if creates_service else ":"
    (bindir / "apt-get").write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\ncase "$*" in *install*) {make} ;; esac\n'
    )
    (bindir / "apt-get").chmod(0o755)
    return bindir


def run(root: Path, bindir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "POLKIT_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_an_apt_image_without_polkit_gets_polkitd(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    bindir = fake_apt(tmp_path, root, creates_service=True)
    done = run(root, bindir)
    assert done.returncode == 0, done.stdout + done.stderr
    installs = [line.split() for line in (tmp_path / "apt.log").read_text().splitlines() if "install" in line]
    assert installs and "polkitd" in installs[0]
    assert (root / SERVICE).is_file()


def test_an_install_that_leaves_no_polkit_service_fails_the_build(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    done = run(root, fake_apt(tmp_path, root, creates_service=False))
    assert done.returncode != 0


def test_an_image_with_polkit_installs_nothing(tmp_path):
    root = tmp_path / "root"
    (root / os.path.dirname(SERVICE)).mkdir(parents=True)
    (root / SERVICE).write_text("[D-BUS Service]\n")
    bindir = fake_apt(tmp_path, root, creates_service=True)
    assert run(root, bindir).returncode == 0
    assert not (tmp_path / "apt.log").exists()


def test_the_live_layer_runs_the_script_on_the_cell_base():
    text = CONTAINERFILE.read_text()
    last_stage = text[text.rindex("\nFROM ${SOURCE_IMAGE}") :]
    assert re.search(r"^COPY live-polkit\.sh (\S+)\n(?:.*\n)*?RUN .*\1", last_stage, flags=re.M)


def test_the_harness_collects_the_x11_session_log_on_a_failed_live_boot():
    assert "~/.xsession-errors" in HARNESS.read_text()


def test_a_wolfi_image_without_polkit_gets_it_from_apk(tmp_path):
    # Wolfi (wolffish) has apk only; live-tpm2-tcti.sh stopped the wolffish:cosmic
    # medium build for want of an apk branch (image-installer run 47841481001),
    # and this script had the same gap. Only the fake apk is on PATH, so the
    # host's own apt-get cannot answer.
    import shutil
    root = tmp_path / "root"
    root.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "apk.log"
    mkdir = shutil.which("mkdir")
    (bindir / "apk").write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\n'
        f'case "$*" in *add*) {mkdir} -p "{root}/{os.path.dirname(SERVICE)}" && : > "{root}/{SERVICE}" ;; esac\n')
    (bindir / "apk").chmod(0o755)
    done = subprocess.run([shutil.which("bash"), str(SCRIPT)],
                          env={"PATH": str(bindir), "POLKIT_ROOT": str(root)},
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "polkit" in log.read_text().split()
    assert (root / SERVICE).is_file()
