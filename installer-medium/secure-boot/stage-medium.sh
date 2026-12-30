#!/usr/bin/env bash
# Apply the Secure Boot mode of a cell to a mounted medium (tunaOS#4955).
#
# Usage (CI): installer-medium/secure-boot/stage-medium.sh MODE ROOT ESP [--dry-run]
#
# MODE is `distro-chain` or `tunaos-key`; anything else stops the build.
#   distro-chain  verifies shim, the loader and every kernel against the
#                 certificate inside shim. A GRUB cell gets no new file: its
#                 image installs the chain. On a systemd-boot cell the distro's
#                 shim and signed systemd-boot are verified and staged first,
#                 because bootc installs systemd-boot only. No key is enrolled.
#                 build-medium.sh sets both inputs, for systemd-boot cells only:
#                   MEDIUM_SB_DISTRO_DIR  the two files (distro-files.sh). Not
#                                         below ROOT: on a composefs medium ROOT
#                                         is the sysroot, not the deployment.
#                   MEDIUM_SB_PINS        sha256 of the vendor certificate in
#                                         shim (bases.toml), space separated
#                   MEDIUM_SB_LOADER_NAME the name shim starts, when it is not
#                                         grub<arch>.efi (bases.toml shim_loader)
#   tunaos-key    verifies, then stages shim, MokManager, the certificate and
#                 the key bundle. Inputs (CI sets them; the defaults name the
#                 image contract in docs/SECURE-BOOT.md):
#                   MEDIUM_SB_SHIM_DIR  shim and MokManager (Microsoft-signed)
#                   MEDIUM_SB_LOADER    systemd-boot signed by ci-sign.sh
#                   MEDIUM_SB_AUTH_DIR  PK.auth, KEK.auth, db.auth from ci-sign.sh
#                   MEDIUM_SB_ENROLL    if-safe (default), manual, off, force
#                   MEDIUM_SB_ARCH      x64 (default) or aa64
# With --dry-run, print the layout and touch nothing.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USAGE="usage: stage-medium.sh MODE ROOT ESP [--dry-run]"
MODE="${1:?${USAGE}}"
ROOT="${2:?${USAGE}}"
ESP="${3:?${USAGE}}"
DRY_RUN="${4:-}"
ARCH="${MEDIUM_SB_ARCH:-x64}"
TOOL=(python3 "${HERE}/secureboot.py")
NAME=()
[[ -n "${MEDIUM_SB_LOADER_NAME:-}" ]] && NAME=(--loader-name "${MEDIUM_SB_LOADER_NAME}")

case "${MODE}" in
distro-chain | tunaos-key) ;;
*)
	echo "secure-boot: unknown mode '${MODE}' (distro-chain or tunaos-key)" >&2
	exit 1
	;;
esac

if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	DISTRO=()
	[[ -n "${MEDIUM_SB_DISTRO_DIR:-}" ]] && DISTRO=(--distro-dir "${MEDIUM_SB_DISTRO_DIR}")
	exec "${TOOL[@]}" plan "${MODE}" --arch "${ARCH}" "${DISTRO[@]}" "${NAME[@]}"
fi

if [[ "${MODE}" = "distro-chain" ]]; then
	BOOT=()
	[[ -d "${ROOT}/boot/loader/entries" ]] && BOOT=(--boot "${ROOT}/boot")
	PINS=()
	if [[ -n "${MEDIUM_SB_DISTRO_DIR:-}" ]]; then
		for pin in ${MEDIUM_SB_PINS:-}; do PINS+=(--pin-sha256 "${pin}"); done
		"${TOOL[@]}" stage-distro --esp "${ESP}" --distro-dir "${MEDIUM_SB_DISTRO_DIR}" \
			--arch "${ARCH}" "${PINS[@]}" "${NAME[@]}"
	fi
	exec "${TOOL[@]}" check --esp "${ESP}" "${BOOT[@]}" --arch "${ARCH}" "${PINS[@]}"
fi

SHARE="${ROOT}/usr/lib/tunaos/secure-boot"
ENROLL="${MEDIUM_SB_ENROLL:-if-safe}"
FORCE=()
[[ "${ENROLL}" = "force" ]] && FORCE=(--allow-force)
exec "${TOOL[@]}" stage --esp "${ESP}" --arch "${ARCH}" --enroll "${ENROLL}" "${FORCE[@]}" \
	--shim-dir "${MEDIUM_SB_SHIM_DIR:-${SHARE}}" \
	--loader "${MEDIUM_SB_LOADER:-${ROOT}/usr/lib/systemd/boot/efi/systemd-boot${ARCH}.efi.signed}" \
	--auth-dir "${MEDIUM_SB_AUTH_DIR:-${SHARE}/keys/auto}"
