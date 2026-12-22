#!/usr/bin/env bash
# Prove every blob embedded in a live medium verifies, without touching a disk
# (tunaOS#4904).
#
# Usage: scripts/live-media-preflight.sh [--root DIR | --image IMAGE | --iso FILE] [--fisherman BIN] [--dry-run]
#
# Runs the fisherman SHIPPED in the medium against a recipe whose disk is the
# sentinel /never-a-device. fisherman validates the media receipt and hashes
# every embedded blob BEFORE it validates the disk, so the one outcome that
# passes is the disk-validation error below: exit 1 plus that exact stderr
# line. Any other outcome (a blob-hash error, exit 0) fails. A medium with no
# media-input.json receipt reports "not run" and exits 0: nothing was verified,
# although the medium can embed an offline payload. On an --iso without a
# receipt this is only a check that the images are present and complete.
# It needs no VM, so it runs before any boot lane.
#
#   --root DIR     live rootfs mounted or unpacked at DIR (default /): run
#                  chroot DIR fisherman, or the binary under DIR directly when
#                  not root.
#   --iso FILE     built live ISO: xorriso finds every rootfs image under
#                  /LiveOS, and each root in it is checked as --root (a group
#                  ISO carries one root per desktop in combined.rootfs.sfs).
#                  Fails when the ISO has no rootfs image, or when a rootfs
#                  image or the offline store image is truncated. Only a root
#                  with a receipt is unpacked in full. Needs xorriso and
#                  squashfs-tools; run as root so chroot works.
#   --image IMAGE  run in `podman run IMAGE` against the image's rootfs.
#   --fisherman    fisherman path inside the root (default: fisherman, looked up
#                  on PATH, or under DIR/usr/bin and DIR/usr/local/bin as non-root).
#
# The expected line lives in scripts/live-media-preflight.pin, keyed to the
# fisherman commit in image-versions.yaml; tests/test_live_media_preflight_pin.py
# fails when the two differ, so a bump cannot slip through unread.
set -euo pipefail

DISK=/never-a-device
PIN="$(dirname "${BASH_SOURCE[0]}")/live-media-preflight.pin"
EXPECTED="$(sed -n 's/^expected=//p' "${PIN}")"
[[ -n "${EXPECTED}" ]] || {
	echo "live-media-preflight: no expected= line in ${PIN}" >&2
	exit 1
}

ROOT=/
IMAGE=""
ISO=""
FISH=fisherman
DRY=0
while [[ $# -gt 0 ]]; do
	case "$1" in
	--root)
		ROOT="${2:?--root needs a directory}"
		shift 2
		;;
	--image)
		IMAGE="${2:?--image needs an image}"
		shift 2
		;;
	--iso)
		ISO="${2:?--iso needs a file}"
		shift 2
		;;
	--fisherman)
		FISH="${2:?--fisherman needs a path}"
		shift 2
		;;
	--dry-run)
		DRY=1
		shift
		;;
	*)
		echo "usage: $0 [--root DIR | --image IMAGE | --iso FILE] [--fisherman BIN] [--dry-run]" >&2
		exit 2
		;;
	esac
done

if [[ -n "${ISO}" ]]; then
	[[ -f "${ISO}" ]] || {
		echo "live-media-preflight: no such ISO: ${ISO}" >&2
		exit 1
	}
	[[ "${DRY}" = 1 ]] || {
		iso_fail() {
			echo "live-media-preflight: $*" >&2
			exit 1
		}
		for tool in xorriso unsquashfs; do
			command -v "${tool}" >/dev/null || iso_fail "${tool} is not installed"
		done
		ISO_WORK="$(mktemp -d)"
		trap 'rm -rf "${ISO_WORK}"' EXIT

		# find_images GLOB: paths under /LiveOS whose name matches GLOB.
		find_images() {
			xorriso -indev "${ISO}" -find /LiveOS -type f -name "$1" 2>/dev/null |
				sed -E "s/^'(.*)'\$/\1/"
		}
		# extract_image PATH FILE: copy an image out of the ISO, then read its
		# tables. A squashfs keeps them at its end, so a truncated image fails
		# here. This does not read the data blocks and is not a blob check.
		extract_image() {
			xorriso -osirrox on -indev "${ISO}" -extract "$1" "$2" >/dev/null 2>&1 ||
				iso_fail "cannot extract $1 from ${ISO}"
			unsquashfs -max-depth 1 -ls "$2" >"${ISO_WORK}/ls" ||
				iso_fail "$1 is truncated or corrupt"
		}

		mapfile -t SFS < <(find_images '*rootfs*')
		[[ ${#SFS[@]} -gt 0 ]] || iso_fail "no rootfs image under /LiveOS in ${ISO}"
		# tacklebox keeps the offline payload store outside the rootfs, in
		# LiveOS/store.squashfs.img; at boot it is mounted at
		# /var/lib/superiso-store. X13s media has none.
		mapfile -t STORES < <(find_images store.squashfs.img)
		if [[ ${#STORES[@]} -gt 0 ]]; then
			extract_image "${STORES[0]}" "${ISO_WORK}/store.sfs"
			echo "live-media-preflight: ${STORES[0]}: image complete (blobs not hashed)"
		fi

		self="${BASH_SOURCE[0]}"
		for f in "${SFS[@]}"; do
			extract_image "${f}" "${ISO_WORK}/rootfs.sfs"
			# combined.rootfs.sfs (shared_store.dedup, scripts/build-iso-group.sh)
			# holds one root per desktop, each in a top-level directory. Every
			# other image is itself one root.
			SUBROOTS=("")
			if [[ "${f##*/}" = combined.rootfs.sfs ]]; then
				mapfile -t SUBROOTS < <(sed -n 's|^squashfs-root/||p' "${ISO_WORK}/ls")
				[[ ${#SUBROOTS[@]} -gt 0 ]] || iso_fail "no desktop in ${f}"
			fi
			for sub in "${SUBROOTS[@]}"; do
				echo "live-media-preflight: checking ${f}${sub:+ (${sub})}"
				# Unpack only the installer configuration first. A full root is
				# many GB, and only a root with a receipt needs it.
				root="${ISO_WORK}/root${sub:+/${sub}}"
				cfg="${sub:+${sub}/}etc/bootc-installer"
				mkdir -p "${root}"
				unsquashfs -no-progress -no-xattrs -f -d "${ISO_WORK}/root" "${ISO_WORK}/rootfs.sfs" "${cfg}" >/dev/null ||
					iso_fail "cannot read ${cfg} in ${f}"
				if [[ -s "${root}/etc/bootc-installer/media-input.json" ]]; then
					unsquashfs -no-progress -no-xattrs -f -d "${ISO_WORK}/root" "${ISO_WORK}/rootfs.sfs" ${sub:+"${sub}"} >/dev/null ||
						iso_fail "cannot unpack ${f}"
					if [[ ${#STORES[@]} -gt 0 ]]; then
						mkdir -p "${root}/var/lib"
						rm -rf "${root}/var/lib/superiso-store"
						unsquashfs -no-progress -no-xattrs -d "${root}/var/lib/superiso-store" "${ISO_WORK}/store.sfs" >/dev/null ||
							iso_fail "cannot unpack ${STORES[0]}"
					fi
				fi
				"${self}" --root "${root}" --fisherman "${FISH}" || exit 1
				rm -rf "${ISO_WORK}/root"
			done
			rm -f "${ISO_WORK}/rootfs.sfs"
		done
		exit 0
	}
fi

if [[ "${DRY}" = 1 ]]; then
	echo "live-media-preflight: would run ${FISH} against disk ${DISK} in ${IMAGE:-${ROOT}} and expect: ${EXPECTED} (dry run)"
	exit 0
fi
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
fail() {
	echo "live-media-preflight: $*" >&2
	exit 1
}

# run_in CMD...: run a command inside the medium's root.
run_in() {
	if [[ -n "${IMAGE}" ]]; then
		podman run --rm --pull=never --security-opt label=disable \
			-v "${WORK}:/preflight" --entrypoint "${1}" "${IMAGE}" "${@:2}"
	elif [[ "${ROOT}" = / ]]; then
		"$@"
	elif [[ "$(id -u)" -ne 0 ]]; then
		# No chroot without root: run the medium's own binary in place.
		local bin="${1}" cand
		if [[ "${bin}" != /* ]]; then
			for cand in /usr/bin /usr/local/bin /bin; do
				[[ -x "${ROOT%/}${cand}/${bin}" ]] && bin="${cand}/${bin}" && break
			done
			[[ "${bin}" = /* ]] || fail "no ${1} under ${ROOT}"
		fi
		"${ROOT%/}${bin}" "${@:2}"
	else
		chroot "${ROOT}" "$@"
	fi
}

# The recipe is built from the medium's own receipt and live recipe.
if [[ -n "${IMAGE}" ]]; then
	CFG="${WORK}/cfg"
	mkdir -p "${CFG}"
	cid="$(podman create --pull=never "${IMAGE}" /bin/true)"
	podman cp "${cid}:/etc/bootc-installer/." "${CFG}/" || {
		podman rm "${cid}" >/dev/null
		fail "no /etc/bootc-installer in ${IMAGE}"
	}
	podman rm "${cid}" >/dev/null
else
	CFG="${ROOT%/}/etc/bootc-installer"
fi
[[ ! -e "${ROOT%/}${DISK}" ]] || fail "sentinel ${DISK} exists in the medium"

# customize-live.sh writes live-iso-mode on every live ISO, and fisherman then
# requires media-input.json: with the marker and no receipt it stops with
# local_source_unavailable before it hashes anything. `tacklebox build`
# (scripts/build-iso-tacklebox.sh, scripts/build-iso-group.sh) writes no
# receipt, but its ISOs do embed an offline payload, normally in
# LiveOS/store.squashfs.img. fisherman cannot verify that payload, so report
# "not run"; it is not a pass.
if [[ ! -s "${CFG}/media-input.json" ]]; then
	why="no media-input.json receipt, so an embedded offline payload is NOT verified"
	echo "live-media-preflight: not run: ${why}"
	[[ -z "${GITHUB_ACTIONS:-}" ]] || echo "::notice::live-media-preflight not run: ${why}"
	exit 0
fi
[[ -s "${CFG}/recipe.json" ]] || fail "missing ${CFG}/recipe.json"

python3 -I - "${CFG}" "${WORK}/recipe.json" "${DISK}" <<'PY' || fail "cannot build the preflight recipe"
import json, pathlib, sys
cfg, out, disk = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
live = json.loads((cfg / "recipe.json").read_text())
media = json.loads((cfg / "media-input.json").read_text())
json.dump(dict(disk=disk, filesystem=live["filesystem"], image=media["image"],
               targetImgref=media["targetImgref"],
               composeFsBackend=live["composeFsBackend"],
               bootloader=live["bootloader"], hostname="media-preflight",
               encryption={"type": "none"}, flatpaks=[]), open(out, "w"))
PY

if [[ -n "${IMAGE}" ]]; then
	RECIPE=/preflight/recipe.json
else
	RECIPE=/tmp/preflight-recipe.json
	if [[ "${ROOT}" = / || "$(id -u)" -ne 0 ]]; then
		RECIPE="${WORK}/recipe.json"
	else
		install -m 0644 "${WORK}/recipe.json" "${ROOT%/}${RECIPE}"
		trap 'rm -rf "${WORK}" "${ROOT%/}${RECIPE}"' EXIT
	fi
fi

rc=0
run_in "${FISH}" "${RECIPE}" 2>"${WORK}/stderr" >"${WORK}/stdout" || rc=$?
if [[ ${rc} -eq 1 ]] && grep -Fxq "${EXPECTED}" "${WORK}/stderr"; then
	echo "live-media-preflight: ok, every embedded blob verified (fisherman stopped at ${DISK})"
	exit 0
fi
echo "live-media-preflight: fisherman exited ${rc}; expected exit 1 with:" >&2
echo "  ${EXPECTED}" >&2
echo "--- fisherman stderr ---" >&2
cat "${WORK}/stderr" >&2
exit 1
