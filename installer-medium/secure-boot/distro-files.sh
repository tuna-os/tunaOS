#!/usr/bin/env bash
# Take the distro's shim and signed systemd-boot out of a cell's live image
# (tunaOS#4955).
#
# Usage (CI, root): installer-medium/secure-boot/distro-files.sh CELL OUT [--dry-run]
#
# The files come from the image, not from the mounted medium: the root of a
# composefs medium is the sysroot, and its /usr is not the image's /usr. This
# script only copies; `secureboot.py stage-distro` verifies the files before
# they reach the ESP. With --dry-run, print the command and exit 0.
set -euo pipefail

USAGE="usage: distro-files.sh CELL OUT [--dry-run]"
CELL="${1:?${USAGE}}"
OUT="${2:?${USAGE}}"
DRY_RUN="${3:-}"
IMAGE="${MEDIUM_LIVE_TAG:-medium-live-${CELL%%:*}-${CELL##*:}}"
FILES=(
	usr/lib/tunaos/secure-boot/distro/shimx64.efi.signed
	usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed
)

if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	echo "podman image mount ${IMAGE}; copy ${FILES[*]} to ${OUT} (dry run)"
	exit 0
fi

rootfs="$(podman image mount "${IMAGE}")"
[[ -n "${rootfs}" && -d "${rootfs}" ]] || {
	echo "secure-boot: cannot mount ${IMAGE}" >&2
	exit 1
}
trap 'podman image unmount "${IMAGE}" >/dev/null 2>&1 || true' EXIT
mkdir -p "${OUT}"
for file in "${FILES[@]}"; do
	# A link would resolve against the build host, not the image.
	[[ -f "${rootfs}/${file}" && ! -L "${rootfs}/${file}" ]] || {
		echo "secure-boot: ${IMAGE} has no file /${file}" >&2
		exit 1
	}
	install -m 0644 "${rootfs}/${file}" "${OUT}/${file##*/}"
done
echo "secure-boot: distro shim and systemd-boot of ${IMAGE} -> ${OUT}"
