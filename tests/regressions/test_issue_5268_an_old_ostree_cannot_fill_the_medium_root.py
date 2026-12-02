"""tunaOS#5268: the hummingbird:cosmic medium must not stop at min-free-space.

What shipped: build-to-disk.sh sized the disk as `podman image inspect` size
x1.25 + 6144 MiB + 3072 MiB, 14057M for the hummingbird:cosmic live image
(grid run 46703632252, job 142843832700). `bootc install to-filesystem`
stopped in the relabel pass with "min-free-space-percent '3%' would be
exceeded". The root was not full: the install used 4.6 GiB at the peak. The
image's ostree (2025.7) reserves free space again for each object that exists
already (fixed in ostree 2026.3, ostreedev/ostree 16e537cb), and bootc
relabels every layer in the transaction of the merge commit (bootc#2088).

Measured on karnataka, 2026-12-02, with the image's own mkfs.xfs and the
live image of current main (ostree 2025.7, 3874 MiB of objects, 5359 MiB by
path): disks of 14057M and 16G stop with that error, 18G and 20G complete.
yellowfin:gnome and bonito:kde ship ostree 2026.4 and install at the old size.

The test runs the real medium_size() of build-to-disk.sh against a stub
podman that serves a sparse root of the measured sizes.

Falsification: behavioural - on the tree that shipped the incident,
medium_size() returns 14057M for this image, under the 16G that failed.
"""

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/build-to-disk.sh"
MIB = 1 << 20
PODMAN_SIZE = 4061481071  # podman image inspect .Size of the live image
UNIQUE_MIB, BY_PATH_MIB = 3874, 5359
FAILED_MIB = 16 * 1024
COMPLETED_MIB = 18 * 1024
OLD_FORMULA_MIB = (PODMAN_SIZE // MIB) * 5 // 4 + 6144 + 3072


def medium_size_function():
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"^medium_size\(\) \{\n.*?^\}\n", text, re.M | re.S)
    assert match, "build-to-disk.sh has no medium_size()"
    return match.group(0)


@pytest.fixture
def live_root(tmp_path):
    """A sparse root with the object sizes of the hummingbird:cosmic live image."""
    root = tmp_path / "root"
    (root / "usr").mkdir(parents=True)
    (root / "var/lib/flatpak").mkdir(parents=True)
    linked = BY_PATH_MIB - UNIQUE_MIB
    with open(root / "usr/image", "wb") as f:
        f.truncate((UNIQUE_MIB - linked) * MIB)
    with open(root / "var/lib/flatpak/object", "wb") as f:
        f.truncate(linked * MIB)
    os.link(root / "var/lib/flatpak/object", root / "var/lib/flatpak/deployed")
    return root


def size_mib(tmp_path, root, ostree_version, backend="ostree"):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    podman = bindir / "podman"
    podman.write_text(
        textwrap.dedent(
            f"""\
            #!/bin/bash
            case "$1 $2" in
            "image inspect") echo {PODMAN_SIZE} ;;
            "image mount") echo {root} ;;
            "image unmount") ;;
            run*) printf "libostree:\\n Version: '%s'\\n Git: 0\\n" "{ostree_version}" ;;
            *) exit 1 ;;
            esac
            """
        )
    )
    podman.chmod(0o755)
    program = (
        f'HERE={ROOT / "installer-medium"}\nINSTALL_IMAGE=medium-live-hummingbird-cosmic\n'
        f"BACKEND={backend}\nBOOT_MIB=2048\n{medium_size_function()}\nmedium_size\n"
    )
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    env.pop("MEDIUM_RAW_SIZE", None)
    out = subprocess.run(["bash", "-euo", "pipefail", "-c", program], env=env,
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out.endswith("M"), out
    return int(out[:-1])


def test_an_old_ostree_gets_a_disk_its_install_completes_on(tmp_path, live_root):
    size = size_mib(tmp_path, live_root, "2025.7")
    assert size > FAILED_MIB
    assert size >= COMPLETED_MIB


def test_a_fixed_ostree_keeps_the_disk_it_had(tmp_path, live_root):
    # A cell whose ostree credits duplicates back is not made larger: the
    # hybrid copies the whole root partition (tunaOS#4974).
    size = size_mib(tmp_path, live_root, "2026.4")
    assert size <= OLD_FORMULA_MIB + 64


def test_an_unreadable_ostree_version_counts_as_affected(tmp_path, live_root):
    assert size_mib(tmp_path, live_root, "") >= COMPLETED_MIB


def test_the_composefs_backend_does_not_import_into_ostree(tmp_path, live_root):
    assert size_mib(tmp_path, live_root, "2025.7", backend="composefs") <= OLD_FORMULA_MIB + 64
