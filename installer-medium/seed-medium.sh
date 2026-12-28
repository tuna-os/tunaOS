#!/usr/bin/env bash
# Mark the root of a finished btrfs medium as a seed (tunaOS#4908). Opt-in.
#
# Usage (CI, root): installer-medium/seed-medium.sh CELL OUT.ISO [--dry-run]
#
# build-medium.sh runs this only with MEDIUM_BTRFS_SEED=1. On a seed the live
# initrd adds a zram sprout (hooks/initrd-90medium-install/medium-seed-zram),
# and io.tunaos.Install.Migrate can then move the live system to the target.
# A seed cannot be mounted read-write, so every step that writes to the root
# must run before this one. A cell with another filesystem is refused. With
# --dry-run, print the commands and exit 0.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
CELL="${1:?usage: seed-medium.sh CELL OUT.ISO [--dry-run]}"
OUT="${2:?usage: seed-medium.sh CELL OUT.ISO [--dry-run]}"
DRY_RUN="${3:-}"

fail() {
	echo "seed-medium: $*" >&2
	exit 1
}

FILESYSTEM="$(python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
print(c.installer_medium_policy().cell(c.load(root / "tunaos.toml"), sys.argv[2])["filesystem"])' \
	"${ROOT}" "${CELL}")"
[[ "${FILESYSTEM}" = "btrfs" ]] || fail "${CELL} has a ${FILESYSTEM} root; only a btrfs root can be a seed"

if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	echo "losetup --find --show --partscan ${OUT}"
	echo "btrfstune -S 1 <root partition of ${OUT}>"
	echo "btrfs inspect-internal dump-super <root partition of ${OUT}> (must show SEEDING; dry run)"
	exit 0
fi
[[ "$(id -u)" -eq 0 ]] || fail "run as root (loop devices)"

loop="$(losetup --find --show --partscan "${OUT}")"
trap 'losetup -d "${loop}"' EXIT
udevadm settle
# The root is the first partition with a filesystem that is neither the ESP
# nor the /boot of a GRUB cell, as in flatpak/bake-flatpaks.sh.
root_part="" fstype=""
for p in "${loop}"p*; do
	ptype="$(blkid -p -s PART_ENTRY_TYPE -o value "$p" | tr '[:upper:]' '[:lower:]' || true)"
	case "${ptype}" in
	c12a7328-f81f-11d2-ba4b-00a0c93ec93b | bc13c2ff-59e6-4262-a352-b275fd6f7172) continue ;;
	esac
	fstype="$(blkid -p -s TYPE -o value "$p" || true)"
	if [[ -n "${fstype}" ]]; then
		root_part="$p"
		break
	fi
done
[[ -n "${root_part}" ]] || fail "no root partition with a filesystem in ${OUT}"
[[ "${fstype}" = "btrfs" ]] || fail "${root_part} of ${OUT} is ${fstype}, not btrfs"

btrfstune -S 1 "${root_part}"
super="$(btrfs inspect-internal dump-super "${root_part}")"
grep -qw SEEDING <<<"${super}" || fail "${root_part} has no SEEDING flag after btrfstune -S 1"
echo "seed-medium: the root of ${OUT} is a btrfs seed"
