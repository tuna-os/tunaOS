"""Size the blank disk that build-to-disk.sh installs a cell into (tunaOS#5268).

Usage: medium-size.py --rootfs DIR --backend BACKEND --ostree-version VERSION
                      [--flatpak-reserve-mb N] [--boot-reserve-mb N]

DIR is the unpacked root of the image to install (`podman image mount`).
VERSION is what `ostree --version` in that image prints, or empty. The
disk size goes to stdout ("<MiB>M"), the measurement to stderr.

The disk is sized from the unpacked root, not from `podman image inspect`:
ostree reserves free space per object written, (size / 4096 + 1) blocks
(ostree-repo-commit.c), so the block rounding of each file counts, and so
does each extra path of a hard link it writes again.

The root must hold two things. After the install, the deployment and the
Flatpak set baked after it: the objects x1.25 + the Flatpak reserve. During
the install, ostree before 2026.3 also reserves space again for each object
that it writes and that exists already, and does not give it back
(ostreedev/ostree 16e537cb, "Fix min-free-space accounting for duplicate
content objects"). bootc relabels every layer commit after the merge
commit (bootc#2088), in the same transaction, so on such an ostree the
transaction reserves the merged tree and every layer again. The
hummingbird:cosmic live image (ostree 2025.7, 3874 MiB of objects, 5359 MiB
by path) used 4.6 GiB of the root at the peak, but the install stopped with
"min-free-space-percent '3%' would be exceeded" on a root of 13.5 GiB and
completed on 15.5 GiB (karnataka, 2026-12-02). The composefs backend does
not import into ostree.
"""

import argparse
import math
import os
import re
import sys
from pathlib import Path

BLOCK = 4096
MIB = 1 << 20
# ostree 2026.3 is the first release with ostreedev/ostree 16e537cb.
OSTREE_FIXED = (2026, 3)
# ostree refuses an object that would leave less than 3% of the root free
# (core.min-free-space-percent, the default bootc keeps).
MIN_FREE = 0.03
# Filesystem and ostree overhead on top of the objects after the install.
FINAL_FACTOR = 1.25
# Margin on the transaction that an affected ostree reserves; at least 20
# percent (tunaOS#5268, owner decision of 2026-12-02).
INSTALL_MARGIN = 1.2


def object_bytes(size):
    """What ostree reserves for one content object of SIZE bytes."""
    return (size // BLOCK + 1) * BLOCK


def measure(rootfs):
    """(unique, by_path): bytes ostree reserves per inode and per path."""
    unique, by_path, seen = 0, 0, set()
    rootfs = Path(rootfs)
    device = rootfs.lstat().st_dev
    for top, dirs, files in os.walk(rootfs):
        dirs[:] = [d for d in dirs if (Path(top) / d).lstat().st_dev == device]
        for name in files:
            st = (Path(top) / name).lstat()
            if not (st.st_mode & 0o170000 == 0o100000):
                continue
            cost = object_bytes(st.st_size)
            by_path += cost
            if (st.st_dev, st.st_ino) not in seen:
                seen.add((st.st_dev, st.st_ino))
                unique += cost
    return unique, by_path


def parse_version(text):
    """(year, release) from an ostree version such as 2025.7, or None."""
    match = re.match(r"\s*(\d+)\.(\d+)", text or "")
    return (int(match[1]), int(match[2])) if match else None


def overcounts_duplicates(backend, ostree_version):
    """True when the install's ostree reserves space again for existing objects.

    An ostree whose version cannot be read counts as affected: a disk that is
    too small fails the build, a larger sparse disk only costs copy time.
    """
    if backend == "composefs":
        return False
    version = parse_version(ostree_version)
    return version is None or version < OSTREE_FIXED


def root_mib(unique, by_path, backend, ostree_version, flatpak_reserve_mb):
    """MiB of root partition for an image with these object sizes (bytes)."""
    final = math.ceil(unique / MIB * FINAL_FACTOR) + flatpak_reserve_mb
    if not overcounts_duplicates(backend, ostree_version):
        return final
    # The layer objects are on disk when the merge transaction starts; it
    # then reserves the merged tree and each relabeled layer again.
    reserved = (unique + 2 * by_path) / MIB * INSTALL_MARGIN
    return max(final, math.ceil(reserved / (1 - MIN_FREE)))


def disk_mib(unique, by_path, backend, ostree_version, flatpak_reserve_mb, boot_reserve_mb):
    return root_mib(unique, by_path, backend, ostree_version, flatpak_reserve_mb) + boot_reserve_mb


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rootfs", required=True)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--ostree-version", default="")
    parser.add_argument("--flatpak-reserve-mb", type=int, default=6144)
    parser.add_argument("--boot-reserve-mb", type=int, default=3072)
    args = parser.parse_args(argv)
    unique, by_path = measure(args.rootfs)
    if unique == 0:
        print(f"medium-size: no files under {args.rootfs}", file=sys.stderr)
        return 1
    size = disk_mib(unique, by_path, args.backend, args.ostree_version,
                    args.flatpak_reserve_mb, args.boot_reserve_mb)
    affected = overcounts_duplicates(args.backend, args.ostree_version)
    print(
        f"medium-size: objects {unique // MIB} MiB ({by_path // MIB} MiB by path), "
        f"backend {args.backend}, ostree {args.ostree_version or 'unknown'}"
        f"{' (reserves duplicates again: sized for the install transaction)' if affected else ''}"
        f" -> {size}M",
        file=sys.stderr,
    )
    print(f"{size}M")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
