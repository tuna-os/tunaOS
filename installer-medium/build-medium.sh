#!/usr/bin/env bash
# Build one installer medium image for a variant:flavor cell (tunaOS#4907, #4913).
#
# Usage (CI, root): installer-medium/build-medium.sh CELL OUT.ISO [--dry-run]
#
# The cell is any supported row of scripts/lib/installer_medium.py (the
# resolver over the tunaos.toml matrix and the image evidence). The build runs
# `bootc install to-disk` once from the cell's live layer image, adds the
# medium-only live boot entry, lays out the hybrid El Torito + GPT image with
# systemd-repart, bakes the fixed Flatpak set and the medium-only sysext, and
# publishes the result as a signed installer OCI image. With --dry-run every
# step prints its command and touches nothing; the pytest and bats suites
# drive that mode without root.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CELL="${1:?usage: build-medium.sh CELL OUT.ISO [--dry-run]}"
OUT="${2:?usage: build-medium.sh CELL OUT.ISO [--dry-run]}"
DRY_RUN="${3:-}"
MEDIUM_DRY_RUN=0
# DRY holds the flag as an array so a real run passes no empty argument.
DRY=()
if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	MEDIUM_DRY_RUN=1
	DRY=(--dry-run)
fi
export MEDIUM_DRY_RUN
# Opt-in btrfs seed medium (tunaOS#4908). An unknown value stops the build: a
# silent default would hand the e2e run a medium that is no seed.
case "${MEDIUM_BTRFS_SEED:-0}" in
0 | 1) ;;
*)
	echo "medium: MEDIUM_BTRFS_SEED must be 0 or 1, not '${MEDIUM_BTRFS_SEED}'" >&2
	exit 1
	;;
esac

# Run one stage. A dry run still executes each stage, which prints its own
# command and exits 0 (every stage takes --dry-run), so a missing or
# non-executable script fails here instead of in CI.
step() {
	echo "medium: $*"
	[[ -x "$1" ]] || {
		echo "medium: stage script missing or not executable: $1" >&2
		exit 1
	}
	"$@"
}

if [[ "${MEDIUM_DRY_RUN}" = "0" && ${EUID} -ne 0 ]]; then
	echo "medium: run as root (bootc install, loop devices, repart)" >&2
	exit 1
fi

# Work area: the raw disk image and the mount points live here. MEDIUM_WORK
# pins it (CI sets it on a big volume); otherwise a fresh temp dir. A dry run
# only names the paths and creates nothing.
if [[ "${MEDIUM_DRY_RUN}" = "1" ]]; then
	WORK="${MEDIUM_WORK:-${TMPDIR:-/tmp}/medium-work.dry-run}"
else
	WORK="${MEDIUM_WORK:-$(mktemp -d "${TMPDIR:-/tmp}/medium-work.XXXXXX")}"
	mkdir -p "${WORK}"
fi
RAW="${WORK}/medium-raw.img"
MNT="${WORK}/mnt"
MEDIUM_LOOP="" MEDIUM_ROOT="" MEDIUM_ESP=""

# Unmount and detach whatever mount-medium.sh set up. Idempotent: it runs
# before repart (CopyBlocks needs the partitions quiescent) and again on exit.
unmount_medium() {
	[[ -n "${MEDIUM_ESP}" ]] && { umount "${MEDIUM_ESP}" 2>/dev/null || true; }
	[[ -n "${MEDIUM_ROOT}" ]] && { umount -R "${MEDIUM_ROOT}" 2>/dev/null || true; }
	[[ -n "${MEDIUM_LOOP}" ]] && { losetup -d "${MEDIUM_LOOP}" 2>/dev/null || true; }
	MEDIUM_LOOP="" MEDIUM_ROOT="" MEDIUM_ESP=""
}
cleanup() {
	unmount_medium
	# Only a directory this run created is removed; an explicit MEDIUM_WORK stays.
	if [[ -z "${MEDIUM_WORK:-}" && "${MEDIUM_DRY_RUN}" = "0" ]]; then
		rm -rf -- "${WORK}"
	fi
}
trap cleanup EXIT

# Secure Boot policy (tunaOS#4955). The mode is explicit and has no default:
# image-installer.yml sets MEDIUM_SECURE_BOOT from the `secure_boot` field of the
# cell, and only for a `secure_boot` dispatch. It runs after the live entry exists, so the check sees
# every boot binary the medium ships. An unknown mode stops the build.
# A systemd-boot cell in distro-chain mode also gets the distro's shim and
# signed systemd-boot, taken out of the live image: the mounted root is the
# sysroot of a composefs medium, so its /usr is not the image's.
secure_boot() {
	[[ -n "${MEDIUM_SECURE_BOOT:-}" ]] || return 0
	local cell
	if [[ "${MEDIUM_SECURE_BOOT}" = "distro-chain" ]]; then
		mapfile -t cell < <(python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
medium = c.installer_medium_policy()
row = medium.cell(c.load(root / "tunaos.toml"), sys.argv[2])
print(row["bootloader"])
print(*row["secure_boot_vendor_sha256"])
base = medium.load_signed_boot().get("secure_boot_bases", {}).get(sys.argv[2].partition(":")[0])
print(medium.load_secure_boot_bases().get(base, {}).get("shim_loader", ""))' "${HERE}/.." "${CELL}")
		[[ ${#cell[@]} -eq 3 ]] || {
			echo "medium: cannot resolve the Secure Boot row of ${CELL}" >&2
			exit 1
		}
		if [[ "${cell[0]}" = "systemd-boot" ]]; then
			export MEDIUM_SB_DISTRO_DIR="${WORK}/secure-boot-distro" MEDIUM_SB_PINS="${cell[1]}"
			export MEDIUM_SB_LOADER_NAME="${cell[2]}"
			step "${HERE}/secure-boot/distro-files.sh" "${CELL}" "${MEDIUM_SB_DISTRO_DIR}" "${DRY[@]}"
		fi
	fi
	step "${HERE}/secure-boot/stage-medium.sh" "${MEDIUM_SECURE_BOOT}" "$@"
}

# Order matters. The live layer (step 1) carries everything the live session
# runs: fishermand and its sockets (daemon/build-fishermand.sh), polkit rules,
# and the desktop's frontend with its autostart (frontends/install-frontend.sh).
# It builds into a staging tree inside the image build and copies over /, so
# both land in the root that build-to-disk.sh installs and that repart copies
# at step 5. Nothing writes the mounted medium's /usr: on ostree and composefs
# cells that mount is the sysroot, not the deployment.
step "${HERE}/build-live-image.sh" "${CELL}" "${DRY[@]}"
# The row came from evidence read on one date; the image tag moves nightly.
# Probe the image this run installs and stop on a different layout.
step "${HERE}/verify-cell-layout.sh" "${CELL}" "${DRY[@]}"
step "${HERE}/build-to-disk.sh" "${CELL}" "${RAW}" "${DRY[@]}"
EVIDENCE="$(dirname "${OUT}")/medium-evidence"
step "${HERE}/sysext/build-sysext.sh" "${EVIDENCE}" "${DRY[@]}"
if [[ "${MEDIUM_DRY_RUN}" = "0" ]]; then
	# shellcheck disable=SC1090
	source <("${HERE}/mount-medium.sh" "${RAW}" "${MNT}")
	step "${HERE}/add-live-entry.sh" "${CELL}" "${MEDIUM_ROOT}" "${MEDIUM_ESP}"
	secure_boot "${MEDIUM_ROOT}" "${MEDIUM_ESP}"
	step "${HERE}/sysext/place-sysext.sh" "${MEDIUM_ROOT}" "${EVIDENCE}/medium-sysinstall.raw"
	sync
	unmount_medium
else
	step "${HERE}/mount-medium.sh" "${RAW}" "${MNT}" "${DRY[@]}"
	step "${HERE}/add-live-entry.sh" "${CELL}" "${MNT}/root" "${MNT}/efi" "${DRY[@]}"
	secure_boot "${MNT}/root" "${MNT}/efi" "${DRY[@]}"
	step "${HERE}/sysext/place-sysext.sh" "${MNT}/root" "${EVIDENCE}/medium-sysinstall.raw" "${DRY[@]}"
fi
step "${HERE}/repart/build-hybrid.sh" "${CELL}" "${RAW}" "${OUT}" "${DRY[@]}"
step "${HERE}/flatpak/bake-flatpaks.sh" "${CELL}" "${OUT}" "${DRY[@]}"
# After the bake, which mounts the root of the finished image and writes to it:
# a seed cannot be mounted read-write. Before chunk-publish, which reads the
# final bytes.
if [[ "${MEDIUM_BTRFS_SEED:-0}" = "1" ]]; then
	step "${HERE}/seed-medium.sh" "${CELL}" "${OUT}" "${DRY[@]}"
fi
step "${HERE}/publish/chunk-publish.py" "${CELL}" "${OUT}" "$(dirname "${OUT}")/medium-layout" "${DRY[@]}"
echo "medium: ${OUT} ready"
