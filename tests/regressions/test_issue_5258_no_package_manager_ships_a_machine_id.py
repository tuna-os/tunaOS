"""tunaOS#5258: no image ships a committed machine-id, whatever its package manager.

ghcr.io/tuna-os/skipjack:gnome (rev 97bb797, built 2026-12-01) carried
`e524ac88eb1a4d4fa16786a1f24e1333` in /etc/machine-id and a
/var/lib/dbus/machine-id. fishermand refused the medium in every skipjack cell
of image-installer run 46703632252: "postfix: medium carries a machine-id
(e524ac88...); it is not pristine". The systemd %post on EL10 runs
`systemd-machine-id-setup` (systemd-257-37.el10, measured in
quay.io/centos/centos:stream10: an empty file holds an id after
`dnf install systemd`). 99-cleanup.sh reset the id on apt only, and the desktop
stages install packages after 99-cleanup.sh.

The tests run the 99-cleanup.sh block for each package manager, run the check
the way Containerfile.final runs it, and run the image verifier against fake
images.

Falsification: behavioural — restore the `if [[ "$PKG_MGR" == "apt" ]]` guard
in 99-cleanup.sh and the dnf, zypper, pacman and emerge cases keep the
committed id; drop the RUN from Containerfile.final and the last-writer test
fails; a verifier that accepts a committed id fails the fake-image tests.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/pristine-machine-id.sh"
CLEANUP = ROOT / "build_scripts/99-cleanup.sh"
FINAL = ROOT / "Containerfile.final"
ENGINE = ROOT / "scripts/build-image-inner.sh"
VERIFY = ROOT / "scripts/verify-image-machine-id.sh"

COMMITTED = "e524ac88eb1a4d4fa16786a1f24e1333\n"


def image_root(tmp_path, machine_id=COMMITTED, dbus=COMMITTED, dnf=False):
    root = tmp_path / "root"
    (root / "etc").mkdir(parents=True)
    (root / "var/lib/dbus").mkdir(parents=True)
    (root / "usr/bin").mkdir(parents=True)
    if machine_id is not None:
        (root / "etc/machine-id").write_text(machine_id)
    if dbus is not None:
        (root / "var/lib/dbus/machine-id").write_text(dbus)
    if dnf:
        (root / "usr/bin/dnf5").write_text("#!/bin/sh\n")
        (root / "usr/bin/dnf5").chmod(0o755)
    return root


def run_check(root, *args):
    env = {**os.environ, "PRISTINE_ROOT": str(root)}
    env.pop("MACHINE_ID_FILE", None)
    env.pop("DBUS_MACHINE_ID_FILE", None)
    return subprocess.run(["bash", str(CHECK), *args], env=env, capture_output=True, text=True)


def cleanup_block():
    """The machine-id block of 99-cleanup.sh: from the first line that calls the
    check back to its `if`, forward to its `fi`."""
    lines = CLEANUP.read_text().splitlines()
    call = next(i for i, line in enumerate(lines) if "checks/pristine-machine-id.sh" in line)
    start = max(i for i in range(call) if lines[i].startswith("if "))
    end = next(i for i in range(call, len(lines)) if lines[i] == "fi")
    return call, "\n".join(lines[start : end + 1])


@pytest.mark.parametrize(
    "pkg_mgr,want", [("apt", "uninitialized\n"), ("dnf", ""), ("zypper", "uninitialized\n"), ("pacman", "uninitialized\n"), ("emerge", "uninitialized\n")]
)
def test_99_cleanup_resets_a_committed_id_for_every_package_manager(tmp_path, pkg_mgr, want):
    root = image_root(tmp_path)
    _, block = cleanup_block()
    block = block.replace("/run/context/", f"{ROOT}/")
    env = {**os.environ, "PKG_MGR": pkg_mgr, "PRISTINE_ROOT": str(root)}
    result = subprocess.run(["bash", "-euo", "pipefail", "-c", block], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (root / "etc/machine-id").read_text() == want
    assert not (root / "var/lib/dbus/machine-id").exists()


def test_the_99_cleanup_reset_is_reached():
    """No `exit 0` comes before the call (AGENTS.md: being invoked is not being reached)."""
    call, _ = cleanup_block()
    lines = CLEANUP.read_text().splitlines()
    early = [i for i, line in enumerate(lines[:call]) if re.match(r"\s*exit\s+0\b", line)]
    assert early == []


@pytest.mark.parametrize(
    "before,dnf,want",
    [
        (COMMITTED, True, ""),
        (COMMITTED, False, "uninitialized\n"),
        ("", True, ""),
        ("uninitialized\n", True, "uninitialized\n"),
        (None, True, ""),
    ],
)
def test_the_final_layer_keeps_the_base_convention(tmp_path, before, dnf, want):
    """Containerfile.final runs the check with no argument: a dnf root gets an
    empty file (not a first boot, machine-id(5)); hummingbird's
    `uninitialized` is kept."""
    root = image_root(tmp_path, machine_id=before, dnf=dnf)
    result = run_check(root)
    assert result.returncode == 0, result.stderr
    assert (root / "etc/machine-id").read_text() == want
    assert not (root / "var/lib/dbus/machine-id").exists()


def test_a_dbus_symlink_to_etc_is_kept(tmp_path):
    root = image_root(tmp_path, dbus=None)
    (root / "var/lib/dbus/machine-id").symlink_to("/etc/machine-id")
    assert run_check(root, "uninitialized").returncode == 0
    assert (root / "var/lib/dbus/machine-id").is_symlink()


def test_an_unknown_target_stops_the_build(tmp_path):
    root = image_root(tmp_path)
    assert run_check(root, "random").returncode != 0
    assert (root / "etc/machine-id").read_text() == COMMITTED


def test_containerfile_final_resets_it_after_the_last_package_install():
    text = FINAL.read_text()
    run = re.search(r"^RUN --mount=type=bind,source=build_scripts/checks/pristine-machine-id\.sh,target=(\S+) *\\\n\s*bash (\S+)$", text, re.M)
    assert run, "Containerfile.final does not run the check"
    assert run.group(1) == run.group(2)
    assert text.rindex("\nFROM ") < run.start()


def test_the_engine_verifies_the_final_image():
    text = ENGINE.read_text()
    final = text.index('--file "Containerfile.final"')
    verify = text.index('./scripts/verify-image-machine-id.sh "${IMAGE_TAG}"')
    assert final < verify


FAKE_PODMAN = r"""#!/usr/bin/env bash
# create <image> ... -> prints an id; cp <id>:<path> <dest> -> copies from $FAKE_IMAGE_ROOT, following a symlink as podman 4.9 does
case "$1" in
create) echo fakectr ;;
rm) exit 0 ;;
cp)
	src="${FAKE_IMAGE_ROOT}${2#*:}"
	if [[ ! -e "$src" ]]; then
		echo "Error: \"${2#*:}\" could not be found on container fakectr: no such file or directory" >&2
		exit 125
	fi
	cp -L "$src" "$3"
	;;
*) exit 2 ;;
esac
"""


def run_verify(tmp_path, root):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "podman").write_text(FAKE_PODMAN)
    (bindir / "podman").chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_IMAGE_ROOT": str(root)}
    return subprocess.run(["bash", str(VERIFY), "localhost/fake:latest"], env=env, capture_output=True, text=True)


@pytest.mark.parametrize("machine_id,dbus", [(COMMITTED, None), ("", COMMITTED)])
def test_the_verifier_refuses_a_committed_id(tmp_path, machine_id, dbus):
    root = image_root(tmp_path, machine_id=machine_id, dbus=dbus)
    result = run_verify(tmp_path, root)
    assert result.returncode == 1
    assert "TUNAOS_IMAGE_MACHINE_ID_FAIL" in result.stderr


@pytest.mark.parametrize("machine_id", ["", "uninitialized\n", None])
def test_the_verifier_accepts_a_pristine_image(tmp_path, machine_id):
    root = image_root(tmp_path, machine_id=machine_id, dbus=None)
    if machine_id is not None:
        (root / "var/lib/dbus/machine-id").symlink_to("../../../etc/machine-id")
    result = run_verify(tmp_path, root)
    assert result.returncode == 0, result.stderr
    assert "TUNAOS_IMAGE_MACHINE_ID_OK" in result.stdout
